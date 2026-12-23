"""Who works when, for the booking calendar (CAL-2).

Everyone's hours are for whoever sees everyone's visits or schedules; others get only their own
(DECISIONS.md "Roles and permissions").
An absence's kind is shown only to people who plan everyone's schedule and to the person herself.
"""

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import current_membership

from .blocks import occurrences
from .models import CalendarBlock, ClosedDay, TimeOffStatus
from .opening import opening
from .shifts import own_people, sees_whole_calendar, shifts_between
from .time_off import between
from .time_off_api import AbsenceSerializer, _is_own, _plans_everyone

# The six weeks of a month grid; the bookings calendar uses the same limit.
MAX_DAYS = 42


class ScheduleRangeSerializer(serializers.Serializer[None]):
    start = serializers.DateField(required=False, help_text="First day.")
    end = serializers.DateField(required=False, help_text="Last day, included.")
    changed_since = serializers.DateTimeField(
        required=False,
        help_text="Only ``changed_blocks``: the blocks changed after this moment, on any day "
        "(also deleted ones), so a calendar knows to read its range again (ADR 008). Without "
        "it, start and end are needed.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if "changed_since" in attrs:
            return attrs
        if attrs.get("start") is None or attrs.get("end") is None:
            raise serializers.ValidationError(_("Give the first and the last day."))
        if not 0 <= (attrs["end"] - attrs["start"]).days < MAX_DAYS:
            raise serializers.ValidationError(
                _("Choose at most %(days)d days.") % {"days": MAX_DAYS}
            )
        return attrs


class CalendarDaySerializer(serializers.Serializer[Any]):
    date = serializers.DateField()
    opens_at = serializers.TimeField(allow_null=True, help_text="Empty when the salon is closed.")
    closes_at = serializers.TimeField(allow_null=True)
    closed_day = serializers.CharField(
        allow_null=True, help_text="The name of a closed day (holiday), if it is one."
    )


class CalendarShiftSerializer(serializers.Serializer[Any]):
    staff_member = serializers.IntegerField()
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()


class BlockOccurrenceSerializer(serializers.Serializer[Any]):
    block = serializers.IntegerField(help_text="The block; change it at scheduling/blocks/.")
    original_start = serializers.DateTimeField(
        help_text="Names the occurrence in changes with scope this or following."
    )
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    all_day = serializers.BooleanField()
    title = serializers.CharField()
    note = serializers.CharField()
    kind = serializers.IntegerField()
    color = serializers.CharField()
    whole_team = serializers.BooleanField()
    staff_members = serializers.ListField(
        child=serializers.IntegerField(), help_text="Empty for the whole team."
    )
    rrule = serializers.CharField(help_text="Empty when the block does not repeat.")
    moved = serializers.BooleanField(help_text="This occurrence was moved on its own.")


class ChangedBlockSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    updated_at = serializers.DateTimeField()


class ScheduleCalendarSerializer(serializers.Serializer[Any]):
    days = CalendarDaySerializer(many=True)
    shifts = CalendarShiftSerializer(many=True)
    absences = AbsenceSerializer(many=True)
    blocks = BlockOccurrenceSerializer(many=True)
    changed_blocks = ChangedBlockSerializer(
        many=True, help_text="Only with changed_since; empty otherwise."
    )


class ScheduleCalendarView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[ScheduleRangeSerializer], responses=ScheduleCalendarSerializer)
    def get(self, request: Request) -> Response:
        """Opening hours, the shifts, approved absences and block occurrences of the days
        (everyone's or one's own), for the calendar's columns and shading; with
        ``changed_since`` only the blocks changed since then."""
        query = ScheduleRangeSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        membership = current_membership(request)
        tenant = membership.tenant
        if "changed_since" in query.validated_data:
            changed = CalendarBlock.objects.for_tenant(tenant).filter(
                updated_at__gt=query.validated_data["changed_since"]
            )
            data: dict[str, Any] = {
                "days": [],
                "shifts": [],
                "absences": [],
                "blocks": [],
                "changed_blocks": list(changed.order_by("updated_at").values("id", "updated_at")),
            }
            return Response(ScheduleCalendarSerializer(data).data)
        first, last = query.validated_data["start"], query.validated_data["end"]
        hours = opening(tenant, first, last)
        closed_days = ClosedDay.objects.for_tenant(tenant).filter(
            date__range=(first, last), is_archived=False
        )
        names = {day.date: day.name for day in closed_days}
        days = []
        for offset in range((last - first).days + 1):
            date = first + dt.timedelta(days=offset)
            open_hours = hours.hours_on(date)
            days.append(
                {
                    "date": date,
                    "opens_at": open_hours[0] if open_hours else None,
                    "closes_at": open_hours[1] if open_hours else None,
                    "closed_day": names.get(date),
                }
            )
        shifts = shifts_between(tenant, first, last).values(
            "staff_member", "date", "start_time", "end_time"
        )
        planner = _plans_everyone(membership)
        rows = between(tenant, first, last).filter(status=TimeOffStatus.APPROVED)
        own = None if sees_whole_calendar(membership) else own_people(membership)
        if own is not None:
            shifts = shifts.filter(staff_member__in=own)
            rows = rows.filter(staff_member__in=own)
        absences = [
            {
                "staff_member": row.staff_member_id,
                "first_day": row.first_day,
                "last_day": row.last_day,
                "kind": row.kind if planner or _is_own(membership, row) else None,
            }
            for row in rows.select_related("staff_member").order_by("first_day", "pk")
        ]
        zone = ZoneInfo(tenant.time_zone)
        blocks = [
            {
                "block": item.block.pk,
                "original_start": item.original_start,
                "starts_at": item.starts_at,
                "ends_at": item.ends_at,
                "all_day": item.block.all_day,
                "title": item.block.title,
                "note": item.block.note,
                "kind": item.block.kind_id,
                "color": item.block.kind.color,
                "whole_team": item.block.whole_team,
                "staff_members": sorted(item.people or ()),
                "rrule": item.block.rrule,
                "moved": item.moved,
            }
            for item in occurrences(
                tenant,
                dt.datetime.combine(first, dt.time(), zone),
                dt.datetime.combine(last + dt.timedelta(days=1), dt.time(), zone),
            )
            if own is None or any(item.covers(person) for person in own)
        ]
        data = {
            "days": days,
            "shifts": list(shifts.order_by("date", "start_time")),
            "absences": absences,
            "blocks": blocks,
            "changed_blocks": [],
        }
        return Response(ScheduleCalendarSerializer(data).data)
