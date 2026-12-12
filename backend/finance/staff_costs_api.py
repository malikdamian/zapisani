"""Monthly staff costs (FIN-3).

Reading needs view_finance and view_all_earnings (they show pay); changes also manage_finance.
"""

from typing import Any

from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import HasPerm, current_membership
from payroll.models import PayrollStatus
from staff.models import StaffMember

from .models import StaffCost
from .staff_costs import copy_previous_month, staff_cost_totals

MONTH_FORMAT = "%Y-%m"


@extend_schema_field({"type": "string", "pattern": r"^\d{4}-\d{2}$", "example": "2026-12"})
class MonthField(serializers.DateField):
    """A month as ``YYYY-MM``, stored as its first day."""

    default_error_messages = {"invalid": _("Enter a month as YYYY-MM.")}

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(format=MONTH_FORMAT, input_formats=[MONTH_FORMAT], **kwargs)


def money(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True, **kwargs)


class StaffCostSerializer(TenantScopedModelSerializer[StaffCost]):
    """The person and the month of an entry do not change; a new entry is created instead."""

    month = MonthField(read_only=True)
    total = money()
    from_payroll = serializers.SerializerMethodField(
        help_text="Written by an approved payroll month: change it in Wynagrodzenia."
    )

    class Meta:
        model = StaffCost
        fields = ["id", "staff_member", "month", *StaffCost.AMOUNT_FIELDS, "total", "from_payroll"]
        read_only_fields = ["staff_member"]
        # One entry per person and month is checked in StaffCostCreateSerializer, with a clearer
        # message than the default one.
        validators: list[Any] = []

    def get_from_payroll(self, cost: StaffCost) -> bool:
        entry = getattr(cost, "payroll_entry", None)
        return entry is not None and entry.payroll.status == PayrollStatus.APPROVED

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is not None and self.get_from_payroll(self.instance):
            raise serializers.ValidationError(
                _("This entry comes from approved pay. Change it in Wynagrodzenia.")
            )
        return attrs


class StaffCostCreateSerializer(StaffCostSerializer):
    month = MonthField()

    class Meta(StaffCostSerializer.Meta):
        read_only_fields = []

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        entered = StaffCost.objects.filter(staff_member=attrs["staff_member"], month=attrs["month"])
        if entered.exists():
            raise serializers.ValidationError(
                {"staff_member": _("This person already has costs for this month.")}
            )
        return attrs


class StaffCostPersonSerializer(serializers.ModelSerializer[StaffMember]):
    class Meta:
        model = StaffMember
        fields = ["id", "first_name", "last_name", "is_active"]


class StaffCostRowSerializer(serializers.Serializer[dict[str, Any]]):
    staff_member = StaffCostPersonSerializer()
    cost = StaffCostSerializer(allow_null=True, help_text="Empty when nothing was entered yet.")


class StaffCostTotalsSerializer(serializers.Serializer[dict[str, Any]]):
    base_salary = money()
    commission = money()
    zus = money()
    tax = money()
    other = money()
    total = money()


class StaffCostMonthSerializer(serializers.Serializer[dict[str, Any]]):
    month = MonthField()
    rows = StaffCostRowSerializer(many=True)
    totals = StaffCostTotalsSerializer()


class StaffCostMonthQuerySerializer(serializers.Serializer[dict[str, Any]]):
    month = MonthField()
    include_inactive = serializers.BooleanField(
        default=False, help_text="Also list inactive people without costs in the month."
    )


class StaffCostCopySerializer(serializers.Serializer[dict[str, Any]]):
    month = MonthField(help_text="The month to fill in from the month before.")


class StaffCostCopyResultSerializer(serializers.Serializer[dict[str, Any]]):
    copied = serializers.IntegerField(help_text="How many entries were created.")


class StaffCostViewSet(
    TenantScopedViewSetMixin[StaffCost],
    HistoryViewSetMixin[StaffCost],
    PartialUpdateMixin[StaffCost],
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[StaffCost],
):
    """Costs of one person in one month. ``POST`` adds the first amounts, ``PATCH`` changes them."""

    queryset = StaffCost.objects.select_related("staff_member", "payroll_entry__payroll")
    serializer_class = StaffCostSerializer
    permission_classes = [
        IsAuthenticated,
        HasPerm(Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS, write=Perm.MANAGE_FINANCE),
    ]

    def get_serializer_class(self) -> type[BaseSerializer[StaffCost]]:
        return StaffCostCreateSerializer if self.action == "create" else StaffCostSerializer

    @extend_schema(responses={201: StaffCostSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().create(request, *args, **kwargs)

    @extend_schema(parameters=[StaffCostMonthQuerySerializer], responses=StaffCostMonthSerializer)
    @action(detail=False, methods=["get"])
    def month(self, request: Request) -> Response:
        """One row per active person, and per inactive person with costs in the month."""
        query = StaffCostMonthQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        month = query.validated_data["month"]
        costs = self.get_queryset().filter(month=month)
        by_person = {cost.staff_member_id: cost for cost in costs}
        people = StaffMember.objects.for_tenant(current_membership(request).tenant)
        if not query.validated_data["include_inactive"]:
            people = people.filter(Q(is_active=True) | Q(pk__in=by_person))
        data = {
            "month": month,
            "rows": [
                {"staff_member": person, "cost": by_person.get(person.pk)} for person in people
            ],
            "totals": staff_cost_totals(costs),
        }
        return Response(StaffCostMonthSerializer(data, context=self.get_serializer_context()).data)

    @extend_schema(request=StaffCostCopySerializer, responses=StaffCostCopyResultSerializer)
    @action(detail=False, methods=["post"], url_path="copy-previous-month")
    def copy_previous_month(self, request: Request) -> Response:
        """Give every active person without costs in the month the amounts of the month before."""
        data = StaffCostCopySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        copied = copy_previous_month(
            current_membership(request).tenant, data.validated_data["month"]
        )
        return Response(StaffCostCopyResultSerializer({"copied": copied}).data)
