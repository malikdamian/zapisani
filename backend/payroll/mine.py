"""Moje zarobki (PAY-3): a person's own month so far and the months the owner approved."""

import calendar
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Exists, OuterRef, QuerySet, Sum

from sales.models import SaleItem, SaleMethod, SalePayment
from staff.models import CommissionRate, StaffMember

from .calculation import ZERO
from .models import ContractType, PayrollEntry, PayrollStatus
from .months import SERVICE_COUNT, service_items
from .pay import agreement_on


@dataclass
class RateLine:
    """The default rate (no name), or the rate of one category or service."""

    name: str | None
    rate: Decimal


@dataclass
class MyPay:
    person: StaffMember
    month: dt.date
    today: dt.date
    contract_type: ContractType | None
    base_salary: Decimal | None
    services_count: int
    services_value: Decimal
    commission: Decimal
    pace_commission: Decimal | None
    rates: list[RateLine] = field(default_factory=list)
    services: list[SaleItem] = field(default_factory=list)
    months: list[PayrollEntry] = field(default_factory=list)

    @property
    def gross_so_far(self) -> Decimal:
        return (self.base_salary or ZERO) + self.commission


def current_rates(person: StaffMember, day: dt.date) -> list[RateLine]:
    rows = (
        CommissionRate.objects.filter(staff_member=person, valid_from__lte=day)
        .select_related("category", "service")
        .order_by("valid_from", "pk")
    )
    latest = {(row.category_id, row.service_id): row for row in rows}
    default = latest.pop((None, None), None)
    lines = [RateLine(None, default.rate)] if default and default.rate is not None else []
    overrides = [
        RateLine(row.category.name if row.category else row.service.name, row.rate)  # type: ignore[union-attr]
        for row in latest.values()
        if row.rate is not None
    ]
    return lines + sorted(overrides, key=lambda line: line.name or "")


def pace(commission: Decimal, today: dt.date) -> Decimal | None:
    """The month's commission at today's pace, to the nearest 10 zł."""
    if commission <= 0:
        return None
    days = calendar.monthrange(today.year, today.month)[1]
    projected = commission * days / today.day
    return (projected / 10).quantize(Decimal(1), ROUND_HALF_UP) * 10


def month_services(person: StaffMember, first: dt.date) -> QuerySet[SaleItem]:
    paid_by_voucher = SalePayment.objects.filter(sale=OuterRef("sale"), method=SaleMethod.VOUCHER)
    return (
        service_items(person.tenant, first)
        .filter(staff_member=person)
        .select_related("sale")
        .annotate(with_voucher=Exists(paid_by_voucher))
        .order_by("-sale__performed_on", "-sale__created_at", "position", "pk")
    )


def my_pay(person: StaffMember, today: dt.date) -> MyPay:
    first = today.replace(day=1)
    services = month_services(person, first)
    totals = services.aggregate(
        count=SERVICE_COUNT, value=Sum("price"), commission=Sum("commission_amount")
    )
    commission = totals["commission"] or ZERO
    agreement = agreement_on(person, first)
    approved = (
        PayrollEntry.objects.for_tenant(person.tenant)
        .filter(staff_member=person, payroll__status=PayrollStatus.APPROVED)
        .select_related("payroll")
        .order_by("-payroll__month")[:12]
    )
    return MyPay(
        person=person,
        month=first,
        today=today,
        contract_type=ContractType(agreement.contract_type) if agreement else None,
        base_salary=agreement.gross_salary if agreement else None,
        services_count=totals["count"],
        services_value=totals["value"] or ZERO,
        commission=commission,
        pace_commission=pace(commission, today),
        rates=current_rates(person, today),
        services=list(services),
        months=list(approved),
    )
