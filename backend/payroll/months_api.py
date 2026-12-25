"""Wynagrodzenia (PAY-2): everyone's pay for a month, corrections, approving and reopening.
Seeing needs view_finance and view_all_earnings; changing needs manage_finance."""

import datetime as dt
from decimal import Decimal
from typing import Any

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import Booking
from core.api import (
    HistoryUserSerializer,
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import HasPerm, current_membership
from finance.recurring import tenant_today
from sales.models import SaleItemKind

from .api import PayStepSerializer, money
from .calculation import ZERO
from .models import ContractType, PayrollEntry, PayrollMonth, PayrollStatus
from .months import (
    approve,
    costs_to_replace,
    open_visits,
    payroll_for,
    recalculate,
    reopen,
    service_items,
)

PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS, write=Perm.MANAGE_FINANCE),
]
TOTAL_FIELDS = (
    "services_value",
    "base_salary",
    "commission",
    "gross",
    "zus",
    "tax",
    "net",
    "other",
    "cost",
)


def correction(label: str) -> serializers.DecimalField:
    return serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal(0),
        allow_null=True,
        required=False,
        help_text=f"Replaces the calculated {label}; empty keeps the calculation.",
    )


class PayrollEntrySerializer(TenantScopedModelSerializer[PayrollEntry]):
    staff_member_name = serializers.CharField(source="staff_member.__str__", read_only=True)
    color = serializers.CharField(source="staff_member.color", read_only=True, allow_null=True)
    contract_type = serializers.ChoiceField(
        choices=ContractType.choices,
        source="agreement.contract_type",
        read_only=True,
        allow_null=True,
        help_text="Empty without a contract on the month's first day.",
    )
    student_under_26 = serializers.BooleanField(
        source="agreement.student_under_26", read_only=True, allow_null=True
    )
    zus = money(source="final_zus", help_text="All ZUS and health insurance, corrected.")
    tax = money(source="final_tax", help_text="The tax advance, corrected.")
    net = money(source="final_net", help_text="Net pay, corrected.")
    cost = money(help_text="Net pay, ZUS, tax and other: what Finance counts.")
    calculated_zus = money(source="zus")
    calculated_tax = money(source="tax")
    calculated_net = money(source="net")
    zus_correction = correction("ZUS")
    tax_correction = correction("tax advance")
    net_correction = correction("net pay")
    other = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal(0), required=False
    )
    is_corrected = serializers.BooleanField(read_only=True)
    steps = PayStepSerializer(many=True, read_only=True)

    class Meta:
        model = PayrollEntry
        fields = [
            "id",
            "staff_member",
            "staff_member_name",
            "color",
            "contract_type",
            "student_under_26",
            "services_count",
            "services_value",
            "base_salary",
            "commission",
            "gross",
            "zus",
            "tax",
            "net",
            "other",
            "cost",
            "calculated_zus",
            "calculated_tax",
            "calculated_net",
            "zus_correction",
            "tax_correction",
            "net_correction",
            "correction_note",
            "is_corrected",
            "steps",
        ]
        read_only_fields = [
            "staff_member",
            "services_count",
            "services_value",
            "base_salary",
            "commission",
            "gross",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        entry = self.instance
        assert entry is not None
        if entry.payroll.status != PayrollStatus.DRAFT:
            raise serializers.ValidationError(_("This month is approved. Reopen it first."))
        values = {
            name: attrs.get(name, getattr(entry, name))
            for name in (*PayrollEntry.CORRECTIONS, "other", "correction_note")
        }
        corrected = any(values[name] is not None for name in PayrollEntry.CORRECTIONS)
        if (corrected or values["other"] > 0) and not values["correction_note"].strip():
            raise serializers.ValidationError(
                {"correction_note": [_("Say why the amount is corrected.")]}
            )
        return attrs


class PayrollTotalsSerializer(serializers.Serializer[dict[str, Any]]):
    services_count = serializers.IntegerField()
    services_value = money()
    base_salary = money()
    commission = money()
    gross = money()
    zus = money()
    tax = money()
    net = money()
    other = money()
    cost = money()


class OpenVisitSerializer(serializers.Serializer[Booking]):
    id = serializers.IntegerField()
    starts_at = serializers.DateTimeField(source="first_start")
    client_name = serializers.CharField(source="client.__str__")
    staff = serializers.SerializerMethodField()

    def get_staff(self, booking: Booking) -> list[str]:
        return sorted({str(item.staff_member) for item in booking.items.all()})


class PayrollMonthSerializer(TenantScopedModelSerializer[PayrollMonth]):
    class Meta:
        model = PayrollMonth
        fields = ["id", "month", "status", "approved_at"]
        read_only_fields = fields


class PayrollMonthDetailSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField()
    month = serializers.DateField()
    status = serializers.ChoiceField(choices=PayrollStatus.choices)
    approved_at = serializers.DateTimeField(allow_null=True)
    approved_by = HistoryUserSerializer(allow_null=True)
    entries = PayrollEntrySerializer(many=True)
    totals = PayrollTotalsSerializer()
    open_visits = OpenVisitSerializer(
        many=True, help_text="Visits still open: approving needs them closed or cancelled."
    )
    costs_to_replace = serializers.ListField(
        child=serializers.CharField(),
        help_text="People with staff costs typed in for the month; approving replaces them.",
    )


class ForMonthQuerySerializer(serializers.Serializer[dict[str, Any]]):
    month = serializers.DateField(required=False, help_text="Any day of the month; this month.")


class ApproveSerializer(serializers.Serializer[dict[str, Any]]):
    replace_costs = serializers.BooleanField(
        default=False, help_text="Replace staff costs typed in for the month."
    )


class CostsToReplaceSerializer(serializers.Serializer[dict[str, Any]]):
    detail = serializers.CharField()
    people = serializers.ListField(child=serializers.CharField())


class PayrollServiceSerializer(serializers.Serializer[Any]):
    date = serializers.DateField(source="sale.performed_on")
    kind = serializers.ChoiceField(choices=SaleItemKind.choices, help_text="service or addon")
    name = serializers.CharField()
    price = money()
    is_free = serializers.BooleanField()
    commission_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    commission_amount = money()
    booking = serializers.IntegerField(source="sale.booking_id", allow_null=True)


def month_detail(payroll: PayrollMonth) -> dict[str, Any]:
    recalculate(payroll)
    entries = list(
        payroll.entries.select_related("staff_member", "agreement", "payroll").order_by(
            "staff_member__position", "staff_member__first_name", "pk"
        )
    )
    totals: dict[str, Any] = {
        name: sum((getattr(entry, name) for entry in entries), ZERO) for name in TOTAL_FIELDS
    }
    totals["zus"] = sum((entry.final_zus for entry in entries), ZERO)
    totals["tax"] = sum((entry.final_tax for entry in entries), ZERO)
    totals["net"] = sum((entry.final_net for entry in entries), ZERO)
    totals["services_count"] = sum(entry.services_count for entry in entries)
    draft = payroll.status == PayrollStatus.DRAFT
    return {
        "id": payroll.pk,
        "month": payroll.month,
        "status": payroll.status,
        "approved_at": payroll.approved_at,
        "approved_by": payroll.approved_by,
        "entries": entries,
        "totals": totals,
        "open_visits": open_visits(payroll.tenant, payroll.month) if draft else [],
        "costs_to_replace": (
            [str(cost.staff_member) for cost in costs_to_replace(payroll, entries)] if draft else []
        ),
    }


class PayrollMonthViewSet(
    TenantScopedViewSetMixin[PayrollMonth],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[PayrollMonth],
):
    """Payroll months, newest first. A draft is recalculated each time it is read, so it
    always follows the month's sales and contracts."""

    queryset = PayrollMonth.objects.select_related("approved_by")
    serializer_class = PayrollMonthSerializer
    permission_classes = PERMISSIONS
    pagination_class = None

    @extend_schema(responses=PayrollMonthDetailSerializer)
    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(PayrollMonthDetailSerializer(month_detail(self.get_object())).data)

    @extend_schema(
        parameters=[ForMonthQuerySerializer], responses=PayrollMonthDetailSerializer, filters=False
    )
    @action(detail=False, methods=["get"], url_path="for-month")
    def for_month(self, request: Request) -> Response:
        """The month's pay, started as a draft the first time it is opened."""
        query = ForMonthQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        day: dt.date = query.validated_data.get("month") or tenant_today(tenant)
        return Response(PayrollMonthDetailSerializer(month_detail(payroll_for(tenant, day))).data)

    @extend_schema(
        request=ApproveSerializer,
        responses={200: PayrollMonthDetailSerializer, 409: CostsToReplaceSerializer},
    )
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        """Writes the staff costs in Finance and locks the month's sales. 400 while visits of
        the month are open; 409 lists typed-in staff costs until ``replace_costs`` is sent."""
        data = ApproveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = current_membership(request)
        payroll = approve(self.get_object(), membership.user, data.validated_data["replace_costs"])
        return Response(PayrollMonthDetailSerializer(month_detail(payroll)).data)

    @extend_schema(request=None, responses=PayrollMonthDetailSerializer)
    @action(detail=True, methods=["post"])
    def reopen(self, request: Request, pk: str | None = None) -> Response:
        """Back to a draft: the month's sales can change again."""
        payroll = reopen(self.get_object())
        return Response(PayrollMonthDetailSerializer(month_detail(payroll)).data)


class PayrollEntryViewSet(
    TenantScopedViewSetMixin[PayrollEntry],
    HistoryViewSetMixin[PayrollEntry],
    PartialUpdateMixin[PayrollEntry],
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[PayrollEntry],
):
    """One person's pay in a month. ``PATCH`` corrects amounts of a draft, with a note."""

    queryset = PayrollEntry.objects.select_related("staff_member", "agreement", "payroll")
    serializer_class = PayrollEntrySerializer
    permission_classes = PERMISSIONS

    @extend_schema(responses=PayrollServiceSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], pagination_class=None)
    def services(self, request: Request, pk: str | None = None) -> Response:
        """The person's services of the month with their commission."""
        entry = self.get_object()
        items = (
            service_items(entry.tenant, entry.payroll.month)
            .filter(staff_member=entry.staff_member)
            .select_related("sale")
            .order_by("sale__performed_on", "sale__created_at", "position", "pk")
        )
        return Response(PayrollServiceSerializer(items, many=True).data)
