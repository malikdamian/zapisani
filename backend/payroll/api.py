"""Contracts, the year's payroll rates and a month's pay (PAY-1). Contracts and pay need
manage_staff and view_all_earnings, like commission rates; the rates are settings."""

import datetime as dt
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import HasPerm, current_membership
from finance.recurring import tenant_today
from staff.models import StaffMember

from .models import ContractType, PayAgreement, PayrollRates
from .pay import MonthPay, month_pay
from .rates import RATE_FIELDS, rates_for

PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.MANAGE_STAFF, Perm.VIEW_ALL_EARNINGS),
]

PAY_STEPS = [
    "pension_employee",
    "disability_employee",
    "sickness_employee",
    "social_employee",
    "health",
    "costs",
    "tax_base",
    "tax",
    "high_tax",
    "tax_reduction",
    "tax_advance",
    "net",
    "pension_employer",
    "disability_employer",
    "accident_employer",
    "labour_fund",
    "fgsp",
    "employer_total",
    "cost",
]
PAY_STEP_CHOICES = [(key, key) for key in PAY_STEPS]


def money(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True, **kwargs)


class PayAgreementSerializer(TenantScopedModelSerializer[PayAgreement]):
    class Meta:
        model = PayAgreement
        fields = [
            "id",
            "staff_member",
            "contract_type",
            "gross_salary",
            "valid_from",
            "student_under_26",
            "sickness_insurance",
        ]
        extra_kwargs: dict[str, dict[str, Any]] = {
            "contract_type": {"required": True},
            "student_under_26": {"help_text": "A contract of mandate only."},
            "sickness_insurance": {"help_text": "A contract of mandate only."},
        }
        # A contract of a day that already has one changes that row.
        validators: list[Any] = []

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs.get("contract_type") != ContractType.MANDATE:
            attrs["student_under_26"] = attrs["sickness_insurance"] = False
        return attrs


class PayStepSerializer(serializers.Serializer[Any]):
    key = serializers.ChoiceField(choices=PAY_STEP_CHOICES)
    amount = money()
    base = money(allow_null=True)
    rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, allow_null=True, help_text="Percent of the base."
    )


class MonthPaySerializer(serializers.Serializer[MonthPay]):
    month = serializers.DateField()
    agreement = PayAgreementSerializer()
    base_salary = money()
    commission = money(help_text="Commission of the month's visits.")
    gross = money(source="slip.gross")
    pension_employee = money(source="slip.pension_employee")
    disability_employee = money(source="slip.disability_employee")
    sickness_employee = money(source="slip.sickness_employee")
    social_employee = money(source="slip.social_employee")
    health = money(source="slip.health")
    costs = money(source="slip.costs")
    tax_base = money(source="slip.tax_base")
    tax = money(source="slip.tax", help_text="The tax advance.")
    net = money(source="slip.net")
    pension_employer = money(source="slip.pension_employer")
    disability_employer = money(source="slip.disability_employer")
    accident_employer = money(source="slip.accident_employer")
    labour_fund = money(source="slip.labour_fund")
    fgsp = money(source="slip.fgsp")
    employer_total = money(source="slip.employer_total")
    cost = money(source="slip.cost", help_text="Gross plus the employer's contributions.")
    steps = PayStepSerializer(source="slip.steps", many=True)


class MonthPayQuerySerializer(TenantScopedSerializer[None]):
    staff_member = serializers.PrimaryKeyRelatedField(queryset=StaffMember.objects.all())
    month = serializers.DateField(required=False, help_text="Any day of the month; this month.")


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("staff_member", int, description="Only this person's contracts.")
        ]
    )
)
class PayAgreementViewSet(
    TenantScopedViewSetMixin[PayAgreement],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[PayAgreement],
):
    """The people's contracts by date. Rows are added from a date and never removed, so past
    months keep their contract."""

    queryset = PayAgreement.objects.all()
    serializer_class = PayAgreementSerializer
    permission_classes = PERMISSIONS
    pagination_class = None

    def get_queryset(self) -> QuerySet[PayAgreement]:
        rows = super().get_queryset()
        if person := self.request.query_params.get("staff_member"):
            if not person.isdigit():
                raise serializers.ValidationError({"staff_member": [_("Enter a number.")]})
            rows = rows.filter(staff_member_id=int(person))
        return rows

    @extend_schema(responses={200: PayAgreementSerializer, 201: PayAgreementSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Sets a contract from a date. A row of the same person and date is changed (200)
        instead of added (201)."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        person, valid_from = data.pop("staff_member"), data.pop("valid_from")
        row, created = PayAgreement.objects.update_or_create(
            tenant=current_membership(request).tenant,
            staff_member=person,
            valid_from=valid_from,
            defaults=data,
        )
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(self.get_serializer(row).data, status=code)

    @extend_schema(
        parameters=[MonthPayQuerySerializer], responses=MonthPaySerializer, filters=False
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def calculation(self, request: Request) -> Response:
        """A person's pay for a month with every step: the contract valid on its first day,
        the commission of its visits and the year's rates. 404 without a contract."""
        query = MonthPayQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        month: dt.date = query.validated_data.get("month") or tenant_today(tenant)
        pay = month_pay(query.validated_data["staff_member"], month)
        if pay is None:
            raise NotFound(_("This person has no contract on the month's first day."))
        return Response(MonthPaySerializer(pay).data)


class PayrollRatesSerializer(TenantScopedModelSerializer[PayrollRates]):
    class Meta:
        model = PayrollRates
        fields = ["id", "year", *RATE_FIELDS]
        read_only_fields = ["year"]


class NewYearSerializer(serializers.Serializer[None]):
    year = serializers.IntegerField(min_value=2000, max_value=2100)


class PayrollRatesViewSet(
    TenantScopedViewSetMixin[PayrollRates],
    HistoryViewSetMixin[PayrollRates],
    PartialUpdateMixin[PayrollRates],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[PayrollRates],
):
    """The rates of each year, newest first. The list always has the current year."""

    queryset = PayrollRates.objects.all()
    serializer_class = PayrollRatesSerializer
    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_SETTINGS)]
    pagination_class = None

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        tenant = current_membership(request).tenant
        rates_for(tenant, tenant_today(tenant).year)
        return super().list(request, *args, **kwargs)

    @extend_schema(request=NewYearSerializer, responses={201: PayrollRatesSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Adds a year: the previous year's rates with what the law changed that year."""
        data = NewYearSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        year = data.validated_data["year"]
        if PayrollRates.objects.for_tenant(tenant).filter(year=year).exists():
            raise serializers.ValidationError({"year": [_("This year already has rates.")]})
        row = rates_for(tenant, year)
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)
