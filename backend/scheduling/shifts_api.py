"""The work schedule (SVC-6). ``view_all_schedules`` or ``edit_all_schedules`` reads everyone's
shifts, others only their own; ``edit_own_schedule`` changes one's own row and
``edit_all_schedules`` everyone's."""

import datetime as dt
from typing import Any

from django.core.validators import RegexValidator
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.fields import Field
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Membership, Tenant
from core.permissions import current_membership
from core.tenancy import request_tenant
from staff.models import StaffMember

from .models import WorkShift
from .opening import opening
from .shifts import (
    Cell,
    CopyReport,
    ReadsSchedule,
    cell_problems,
    copy_shifts,
    editable_people,
    month_pairs,
    month_range,
    save_cells,
    visible_shifts,
    week_pairs,
)

MONTH = RegexValidator(r"^\d{4}-(0[1-9]|1[0-2])$", _("Enter a month as YYYY-MM."))
# More than this on one day is a mistake (a split day has two).
MAX_SHIFTS_A_DAY = 3


class WorkShiftSerializer(TenantScopedModelSerializer[WorkShift]):
    class Meta:
        model = WorkShift
        fields = ["id", "staff_member", "date", "start_time", "end_time"]
        read_only_fields = fields


class TenantPeopleMixin:
    """Limits the ``staff_member`` field of a plain serializer to the request's business."""

    context: dict[str, Any]

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        fields: dict[str, Field[Any, Any, Any, Any]] = super().get_fields()  # type: ignore[misc]
        tenant = request_tenant(self.context.get("request"))
        field = fields["staff_member"]
        assert isinstance(field, serializers.PrimaryKeyRelatedField)
        field.queryset = (
            StaffMember.objects.for_tenant(tenant) if tenant else StaffMember.objects.none()
        )
        return fields


class ShiftTimesSerializer(serializers.Serializer[dict[str, Any]]):
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()


class ShiftCellSerializer(TenantPeopleMixin, serializers.Serializer[dict[str, Any]]):
    staff_member = serializers.PrimaryKeyRelatedField(queryset=StaffMember.objects.none())
    date = serializers.DateField()
    shifts = ShiftTimesSerializer(many=True, help_text="Empty to clear the day.")

    def validate_shifts(self, shifts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(shifts) > MAX_SHIFTS_A_DAY:
            raise serializers.ValidationError(
                _("A person can have at most %(count)s shifts a day.") % {"count": MAX_SHIFTS_A_DAY}
            )
        return shifts


class ShiftChangesSerializer(serializers.Serializer[dict[str, Any]]):
    month = serializers.CharField(validators=[MONTH])
    cells = ShiftCellSerializer(many=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        first, last = month_range(attrs["month"])
        tenant = current_membership(self.context["request"]).tenant
        hours = opening(tenant, first, last)
        cells: list[Cell] = []
        errors: dict[int, dict[str, list[str]]] = {}
        seen: set[tuple[int, Any]] = set()
        for index, data in enumerate(attrs["cells"]):
            cell = Cell(
                data["staff_member"],
                data["date"],
                [(shift["start_time"], shift["end_time"]) for shift in data["shifts"]],
            )
            key = (cell.staff_member.pk, cell.date)
            if not first <= cell.date <= last:
                errors[index] = {"date": [str(_("The day is not in this month."))]}
            elif key in seen:
                errors[index] = {"date": [str(_("This day of this person is sent twice."))]}
            elif problems := cell_problems(cell, hours):
                errors[index] = {"shifts": problems}
            seen.add(key)
            cells.append(cell)
        if errors:
            raise serializers.ValidationError({"cells": errors})
        attrs["cells"] = cells
        return attrs


class CopyMonthSerializer(TenantPeopleMixin, serializers.Serializer[dict[str, Any]]):
    month = serializers.CharField(validators=[MONTH], help_text="The month to fill.")
    staff_member = serializers.PrimaryKeyRelatedField(
        queryset=StaffMember.objects.none(),
        required=False,
        help_text="Only this person; everyone the user may plan when empty.",
    )


class CopyWeekSerializer(CopyMonthSerializer):
    week_start = serializers.DateField(help_text="The Monday of the week to copy.")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        first, last = month_range(attrs["month"])
        week_start = attrs["week_start"]
        if week_start.weekday() != 0:
            raise serializers.ValidationError({"week_start": [_("Choose a Monday.")]})
        if week_start > last or week_start + dt.timedelta(days=6) < first:
            raise serializers.ValidationError({"week_start": [_("The week is not in this month.")]})
        return attrs


class CopyReportSerializer(serializers.Serializer[CopyReport]):
    copied = serializers.IntegerField(help_text="Days copied.")
    skipped = serializers.IntegerField(
        help_text=(
            "Days left as they were: already planned, the salon is closed, "
            "or the person has time off."
        )
    )


def _people(membership: Membership, tenant: Tenant, only: StaffMember | None) -> list[StaffMember]:
    """The people to plan: ``only``, or everyone the member may plan. 403 for anyone else."""
    allowed = editable_people(membership)
    people = StaffMember.objects.for_tenant(tenant) if allowed is None else allowed
    if only is not None:
        if not people.filter(pk=only.pk).exists():
            raise PermissionDenied(_("You can change only your own schedule."))
        return [only]
    return list(people)


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("month", str, description="YYYY-MM; every shift when empty."),
            OpenApiParameter("staff_member", int, description="Only this person's shifts."),
        ]
    )
)
class WorkShiftViewSet(
    TenantScopedViewSetMixin[WorkShift],
    mixins.ListModelMixin,
    viewsets.GenericViewSet[WorkShift],
):
    """Shifts by date. Changed in bulk: ``changes/`` sets whole days of people."""

    queryset = WorkShift.objects.all()
    serializer_class = WorkShiftSerializer
    permission_classes = [IsAuthenticated, ReadsSchedule]
    pagination_class = None

    def get_queryset(self) -> QuerySet[WorkShift]:
        shifts = visible_shifts(current_membership(self.request), super().get_queryset())
        params = self.request.query_params
        if month := params.get("month"):
            try:
                MONTH(month)
            except Exception as error:
                raise serializers.ValidationError({"month": [MONTH.message]}) from error
            shifts = shifts.filter(date__range=month_range(month))
        if person := params.get("staff_member"):
            if not person.isdigit():
                raise serializers.ValidationError({"staff_member": [_("Enter a number.")]})
            shifts = shifts.filter(staff_member_id=int(person))
        return shifts

    def _month_response(self, membership: Membership, month: str) -> Response:
        month_shifts = WorkShift.objects.for_tenant(membership.tenant).filter(
            date__range=month_range(month)
        )
        shifts = visible_shifts(membership, month_shifts)
        return Response(WorkShiftSerializer(shifts, many=True).data)

    @extend_schema(
        request=ShiftChangesSerializer,
        responses=WorkShiftSerializer(many=True),
    )
    @action(detail=False, methods=["post"])
    def changes(self, request: Request) -> Response:
        """Sets the shifts of whole days, validated and saved together.

        Returns the month's shifts after the change.
        """
        membership = current_membership(request)
        allowed = editable_people(membership)
        if allowed is not None and not allowed.exists():
            raise PermissionDenied(_("You cannot change the schedule."))
        serializer = ShiftChangesSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        cells: list[Cell] = serializer.validated_data["cells"]
        if allowed is not None:
            ids = set(allowed.values_list("pk", flat=True))
            if any(cell.staff_member.pk not in ids for cell in cells):
                raise PermissionDenied(_("You can change only your own schedule."))
        save_cells(membership.tenant, cells)
        return self._month_response(membership, serializer.validated_data["month"])

    @extend_schema(request=CopyWeekSerializer, responses=CopyReportSerializer)
    @action(detail=False, methods=["post"], url_path="copy-week")
    def copy_week(self, request: Request) -> Response:
        """Copies a week to the rest of the month; days already planned stay as they are."""
        membership = current_membership(request)
        data = CopyWeekSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        people = _people(membership, membership.tenant, data.validated_data.get("staff_member"))
        first, last = month_range(data.validated_data["month"])
        pairs = week_pairs(data.validated_data["week_start"], first, last)
        report = copy_shifts(membership.tenant, people, pairs)
        return Response(CopyReportSerializer(report).data)

    @extend_schema(request=CopyMonthSerializer, responses=CopyReportSerializer)
    @action(detail=False, methods=["post"], url_path="copy-month")
    def copy_month(self, request: Request) -> Response:
        """Copies the previous month, weekday by weekday; days already planned stay as they are."""
        membership = current_membership(request)
        data = CopyMonthSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        people = _people(membership, membership.tenant, data.validated_data.get("staff_member"))
        pairs = month_pairs(*month_range(data.validated_data["month"]))
        report = copy_shifts(membership.tenant, people, pairs)
        return Response(CopyReportSerializer(report).data)
