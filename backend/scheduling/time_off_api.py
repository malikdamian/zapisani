"""Time off (SVC-7). ``edit_own_schedule`` lets a person request and cancel her own;
``edit_all_schedules`` adds anyone's and approves or rejects requests.

Without ``edit_all_schedules`` a person sees only her own time off. The schedule grid reads
``absences/``: the approved days off of everyone the user may see, with the kind only where she
may see it (L4 is health data).
"""

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import (
    HistoryUserSerializer,
    HistoryViewSetMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Membership, Perm
from core.permissions import current_membership

from .models import TimeOff, TimeOffKind, TimeOffStatus
from .shifts import ReadsSchedule, month_range, own_people, sees_all_schedules
from .shifts_api import MONTH
from .time_off import ACTIVE, between, decide, overlaps, request_time_off

# A longer time off is almost always a typo in the year.
MAX_LENGTH = dt.timedelta(days=366)


def _plans_everyone(membership: Membership) -> bool:
    return membership.has_perm(Perm.EDIT_ALL_SCHEDULES)


def _own_requests(membership: Membership) -> set[int]:
    """The people a member who does not plan everyone may request time off for: only herself."""
    return own_people(membership) if membership.has_perm(Perm.EDIT_OWN_SCHEDULE) else set()


def _is_own(membership: Membership, time_off: TimeOff) -> bool:
    return time_off.staff_member.membership_id == membership.pk


class TimeOffSerializer(TenantScopedModelSerializer[TimeOff]):
    requested_by = HistoryUserSerializer(read_only=True, allow_null=True)
    decided_by = HistoryUserSerializer(
        read_only=True, allow_null=True, help_text="Who approved, rejected or cancelled it."
    )

    class Meta:
        model = TimeOff
        fields = [
            "id",
            "staff_member",
            "first_day",
            "last_day",
            "kind",
            "status",
            "note",
            "requested_by",
            "decided_by",
            "decided_at",
            "created_at",
        ]
        read_only_fields = ["status", "decided_at", "created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        person, first, last = attrs["staff_member"], attrs["first_day"], attrs["last_day"]
        if last < first:
            raise serializers.ValidationError(
                {"last_day": [_("The last day cannot be before the first day.")]}
            )
        if last - first >= MAX_LENGTH:
            raise serializers.ValidationError(
                {"last_day": [_("Time off can last at most a year.")]}
            )
        if not person.is_active:
            raise serializers.ValidationError(
                {"staff_member": [_("This person is no longer active.")]}
            )
        if overlaps(person, first, last):
            raise serializers.ValidationError(
                {"first_day": [_("This person already has time off on some of these days.")]}
            )
        return attrs


class AbsenceSerializer(serializers.Serializer[Any]):
    staff_member = serializers.IntegerField()
    first_day = serializers.DateField()
    last_day = serializers.DateField()
    kind = serializers.ChoiceField(
        choices=TimeOffKind.choices,
        allow_null=True,
        help_text="Empty for other people's time off, unless the user plans everyone's schedule.",
    )


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("month", str, description="YYYY-MM: time off with a day in it."),
            OpenApiParameter("staff_member", int, description="Only this person's time off."),
            OpenApiParameter("status", str, enum=TimeOffStatus.values),
        ]
    )
)
class TimeOffViewSet(
    TenantScopedViewSetMixin[TimeOff],
    HistoryViewSetMixin[TimeOff],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[TimeOff],
):
    """Time off, the latest first. Changed only by approve, reject and cancel."""

    queryset = TimeOff.objects.select_related("staff_member", "requested_by", "decided_by")
    serializer_class = TimeOffSerializer
    permission_classes = [IsAuthenticated, ReadsSchedule]
    pagination_class = None

    def get_queryset(self) -> QuerySet[TimeOff]:
        rows = super().get_queryset()
        membership = current_membership(self.request)
        if not _plans_everyone(membership):
            rows = rows.filter(staff_member__membership=membership)
        if self.action != "list":
            return rows
        params = self.request.query_params
        if month := params.get("month"):
            try:
                MONTH(month)
            except Exception as error:
                raise serializers.ValidationError({"month": [MONTH.message]}) from error
            first, last = month_range(month)
            rows = rows.filter(first_day__lte=last, last_day__gte=first)
        if person := params.get("staff_member"):
            if not person.isdigit():
                raise serializers.ValidationError({"staff_member": [_("Enter a number.")]})
            rows = rows.filter(staff_member_id=int(person))
        if wanted := params.get("status"):
            if wanted not in TimeOffStatus.values:
                raise serializers.ValidationError({"status": [_("Choose a valid status.")]})
            rows = rows.filter(status=wanted)
        return rows

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Requests time off. It waits for approval when the business wants that and the author
        does not plan everyone's schedule; otherwise it is approved at once."""
        membership = current_membership(request)
        allowed = None if _plans_everyone(membership) else _own_requests(membership)
        if allowed is not None and not allowed:
            raise PermissionDenied(_("You cannot request time off."))
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        person = serializer.validated_data["staff_member"]
        if allowed is not None and person.pk not in allowed:
            raise PermissionDenied(_("You can request time off only for yourself."))
        time_off = request_time_off(membership, TimeOff(**serializer.validated_data))
        return Response(self.get_serializer(time_off).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        parameters=[OpenApiParameter("month", str, required=True, description="YYYY-MM.")],
        responses=AbsenceSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"])
    def absences(self, request: Request) -> Response:
        """Approved days off with a day in the month, for the schedule grid: everyone's with
        ``view_all_schedules`` or ``edit_all_schedules``, otherwise one's own."""
        month = request.query_params.get("month", "")
        try:
            MONTH(month)
        except Exception as error:
            raise serializers.ValidationError({"month": [MONTH.message]}) from error
        membership = current_membership(request)
        rows = between(membership.tenant, *month_range(month)).filter(status=TimeOffStatus.APPROVED)
        if not sees_all_schedules(membership):
            rows = rows.filter(staff_member__membership=membership)
        planner = _plans_everyone(membership)
        absences = [
            {
                "staff_member": row.staff_member_id,
                "first_day": row.first_day,
                "last_day": row.last_day,
                "kind": row.kind if planner or _is_own(membership, row) else None,
            }
            for row in rows.select_related("staff_member").order_by("first_day", "pk")
        ]
        return Response(AbsenceSerializer(absences, many=True).data)

    def _decide(self, decision: TimeOffStatus) -> Response:
        membership = current_membership(self.request)
        if not _plans_everyone(membership):
            raise PermissionDenied(_("Only people who plan everyone's schedule decide on it."))
        time_off = self.get_object()
        if time_off.status != TimeOffStatus.REQUESTED:
            raise serializers.ValidationError(_("This request has already been decided."))
        decide(time_off, membership.user, decision)
        return Response(self.get_serializer(time_off).data)

    @extend_schema(request=None, responses=TimeOffSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(TimeOffStatus.APPROVED)

    @extend_schema(request=None, responses=TimeOffSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(TimeOffStatus.REJECTED)

    @extend_schema(request=None, responses=TimeOffSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str | None = None) -> Response:
        """Cancels a waiting or approved time off; the person's shifts count again.

        The person cancels her own only until it starts.
        """
        membership = current_membership(request)
        time_off = self.get_object()
        planner = _plans_everyone(membership)
        if not planner and time_off.staff_member_id not in _own_requests(membership):
            raise PermissionDenied(_("You can cancel only your own time off."))
        if time_off.status not in ACTIVE:
            raise serializers.ValidationError(_("This time off is already rejected or cancelled."))
        today = timezone.localdate(timezone=ZoneInfo(membership.tenant.time_zone))
        started = time_off.status == TimeOffStatus.APPROVED and time_off.first_day <= today
        if not planner and started:
            raise serializers.ValidationError(
                _("Ask the person who plans the schedule to cancel time off that has started.")
            )
        decide(time_off, membership.user, TimeOffStatus.CANCELLED)
        return Response(self.get_serializer(time_off).data)
