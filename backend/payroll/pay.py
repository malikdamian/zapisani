"""A person's pay for a month: the contract valid on its first day, the commission of the
month's visits and the calculation (DECISIONS.md "Pay")."""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Sum

from sales.models import SaleItem
from staff.models import StaffMember

from .calculation import ZERO, Payslip, Rates, Terms, calculate
from .models import PayAgreement
from .rates import rates_for


@dataclass
class MonthPay:
    agreement: PayAgreement
    month: dt.date
    base_salary: Decimal
    commission: Decimal
    slip: Payslip


def agreement_on(person: StaffMember, day: dt.date) -> PayAgreement | None:
    return person.pay_agreements.filter(valid_from__lte=day).order_by("-valid_from").first()


def commission_in(person: StaffMember, month: dt.date) -> Decimal:
    """Commission of the month's visits: counted by the visit's day, from active sales."""
    first = month.replace(day=1)
    following = (first + dt.timedelta(days=32)).replace(day=1)
    total = SaleItem.objects.filter(
        sale__tenant=person.tenant,
        sale__is_voided=False,
        sale__performed_on__gte=first,
        sale__performed_on__lt=following,
        staff_member=person,
    ).aggregate(total=Sum("commission_amount"))["total"]
    return total or ZERO


def month_pay(person: StaffMember, month: dt.date, taxed_before: Decimal = ZERO) -> MonthPay | None:
    """None without a contract on the month's first day."""
    first = month.replace(day=1)
    agreement = agreement_on(person, first)
    if agreement is None:
        return None
    commission = commission_in(person, first)
    rates = rates_for(person.tenant, first.year).rates()
    slip = pay_slip(agreement, commission, rates, taxed_before)
    return MonthPay(agreement, first, agreement.gross_salary, commission, slip)


def pay_slip(
    agreement: PayAgreement, commission: Decimal, rates: Rates, taxed_before: Decimal = ZERO
) -> Payslip:
    terms = Terms(
        agreement.contract_type,  # type: ignore[arg-type]
        student_under_26=agreement.student_under_26,
        sickness_insurance=agreement.sickness_insurance,
    )
    return calculate(agreement.gross_salary + commission, terms, rates, taxed_before)
