"""Who works when, for the booking calendar (CAL-2).

The calendar shows everyone's hours to everyone, because staff book and cover for each other
(DECISIONS.md "Roles and permissions"); ``view_all_schedules`` limits only the month schedule.
An absence's kind is shown only to people who plan everyone's schedule and to the person herself.
"""

import datetime as dt
from typing import Any

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import current_membership

from .models import ClosedDay, TimeOffStatus
from .opening import opening
from .shifts import shifts_between
from .time_off import between
from .time_off_api import AbsenceSerializer, _is_own, _plans_everyone

# A week now, a month in step 3b; the bookings calendar uses the same limit.
MAX_DAYS = 42


class ScheduleRangeSerializer(serializers.Serializer[None]):
    start = serializers.DateField(help_text="First day.")
    end = serializers.DateField(help_text="Last day, included.")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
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


class ScheduleCalendarSerializer(serializers.Serializer[Any]):
    days = CalendarDaySerializer(many=True)
    shifts = CalendarShiftSerializer(many=True)
    absences = AbsenceSerializer(many=True)


class ScheduleCalendarView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[ScheduleRangeSerializer], responses=ScheduleCalendarSerializer)
    def get(self, request: Request) -> Response:
        """Opening hours, everyone's shifts and approved absences of the days, for the
        calendar's columns and shading."""
        query = ScheduleRangeSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        first, last = query.validated_data["start"], query.validated_data["end"]
        membership = current_membership(request)
        tenant = membership.tenant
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
        absences = [
            {
                "staff_member": row.staff_member_id,
                "first_day": row.first_day,
                "last_day": row.last_day,
                "kind": row.kind if planner or _is_own(membership, row) else None,
            }
            for row in rows.select_related("staff_member").order_by("first_day", "pk")
        ]
        data = {
            "days": days,
            "shifts": list(shifts.order_by("date", "start_time")),
            "absences": absences,
        }
        return Response(ScheduleCalendarSerializer(data).data)
