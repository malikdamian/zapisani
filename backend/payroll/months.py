"""Wynagrodzenia (PAY-2, DECISIONS.md "Pay"): a month's draft from its closed visits, approving
it into Finance's staff costs, and reopening it."""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, Min, Q, QuerySet, Sum
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from bookings.models import Booking
from bookings.visits import EDITABLE_STATUSES
from core.models import Tenant, User
from finance.models import StaffCost
from sales.models import WORK_KINDS, SaleItem, SaleItemKind
from staff.models import StaffMember

from .calculation import CENT, ZERO, Step
from .models import PayrollEntry, PayrollMonth, PayrollStatus
from .pay import agreement_on, pay_slip
from .rates import rates_for

SERVICE_COUNT = Count("pk", filter=Q(kind=SaleItemKind.SERVICE))


class CostsToReplace(APIException):
    """Approving would replace staff costs typed in by hand; the client asks first."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "costs_to_replace"


def next_month(first: dt.date) -> dt.date:
    return (first + dt.timedelta(days=32)).replace(day=1)


def payroll_for(tenant: Tenant, day: dt.date) -> PayrollMonth:
    payroll, _created = PayrollMonth.objects.get_or_create(tenant=tenant, month=day.replace(day=1))
    return payroll


def service_items(tenant: Tenant, first: dt.date) -> QuerySet[SaleItem]:
    """Services and add-ons of the month's visits from active sales, counted by the visit's day.
    ``SERVICE_COUNT`` counts the services alone."""
    return SaleItem.objects.filter(
        sale__tenant=tenant,
        sale__is_voided=False,
        sale__performed_on__gte=first,
        sale__performed_on__lt=next_month(first),
        kind__in=WORK_KINDS,
        staff_member__isnull=False,
    )


def _taxed_before(tenant: Tenant, first: dt.date) -> dict[int, Decimal]:
    rows = (
        PayrollEntry.objects.for_tenant(tenant)
        .filter(payroll__month__gte=first.replace(month=1), payroll__month__lt=first)
        .values("staff_member")
        .annotate(total=Sum("tax_base"))
    )
    return {row["staff_member"]: row["total"] for row in rows}


def _step(step: Step) -> dict[str, str | None]:
    def text(value: Decimal | None) -> str | None:
        return None if value is None else str(value)

    return {
        "key": step.key,
        "amount": str(step.amount),
        "base": text(step.base),
        "rate": text(step.rate),
    }


def recalculate(payroll: PayrollMonth) -> None:
    """Brings a draft up to date with the month's sales and contracts. Corrections stay, and
    only changed rows are saved, so the history shows real changes."""
    if payroll.status != PayrollStatus.DRAFT:
        return
    tenant, first = payroll.tenant, payroll.month
    stats = {
        row["staff_member"]: row
        for row in service_items(tenant, first)
        .values("staff_member")
        .annotate(count=SERVICE_COUNT, value=Sum("price"), commission=Sum("commission_amount"))
    }
    rates = rates_for(tenant, first.year).rates()
    taxed = _taxed_before(tenant, first)
    entries = {entry.staff_member_id: entry for entry in payroll.entries.all()}
    people = (
        StaffMember.objects.for_tenant(tenant)
        .filter(
            Q(is_active=True, pay_agreements__valid_from__lte=first)
            | Q(pk__in=stats)
            | Q(pk__in=entries)
        )
        .distinct()
    )
    for person in people:
        row = stats.get(person.pk)
        commission = (row["commission"] if row else None) or ZERO
        agreement = agreement_on(person, first)
        values: dict[str, Any] = {
            "agreement": agreement,
            "services_count": row["count"] if row else 0,
            "services_value": (row["value"] if row else None) or ZERO,
            "commission": commission,
        }
        if agreement is None:
            # Without a contract there is nothing to count ZUS or tax from.
            values |= {
                "base_salary": ZERO,
                "gross": commission,
                "tax_base": ZERO,
                "zus": ZERO,
                "tax": ZERO,
                "net": commission,
                "steps": [],
            }
        else:
            slip = pay_slip(agreement, commission, rates, taxed.get(person.pk, ZERO))
            values |= {
                "base_salary": agreement.gross_salary,
                "gross": slip.gross,
                "tax_base": slip.tax_base,
                "zus": slip.social_employee + slip.health + slip.employer_total,
                "tax": slip.tax,
                "net": slip.net,
                "steps": [_step(step) for step in slip.steps],
            }
        entry = entries.get(person.pk) or PayrollEntry(
            tenant=tenant, payroll=payroll, staff_member=person
        )
        if entry.pk is None or any(getattr(entry, name) != value for name, value in values.items()):
            for name, value in values.items():
                setattr(entry, name, value)
            entry.save()


def open_visits(tenant: Tenant, first: dt.date) -> list[Booking]:
    """The month's visits still scheduled or confirmed: their services are not counted yet."""
    zone = ZoneInfo(tenant.time_zone)
    start = dt.datetime.combine(first, dt.time(), zone)
    end = dt.datetime.combine(next_month(first), dt.time(), zone)
    return list(
        Booking.objects.for_tenant(tenant)
        .filter(status__in=EDITABLE_STATUSES)
        .annotate(first_start=Min("items__starts_at"))
        .filter(first_start__gte=start, first_start__lt=end)
        .select_related("client")
        .prefetch_related("items__staff_member")
        .order_by("first_start", "pk")
    )


def costs_to_replace(payroll: PayrollMonth, entries: list[PayrollEntry]) -> list[StaffCost]:
    """Staff costs typed in by hand for people this month pays."""
    people = [entry.staff_member_id for entry in entries if entry.cost > 0]
    return list(
        StaffCost.objects.for_tenant(payroll.tenant)
        .filter(month=payroll.month, staff_member__in=people, payroll_entry__isnull=True)
        .select_related("staff_member")
    )


def staff_cost_amounts(entry: PayrollEntry) -> dict[str, Decimal]:
    """Net pay split between base and commission in proportion to their gross amounts, ZUS and
    tax as paid, so the staff cost's total is the entry's cost."""
    net = entry.final_net
    paid = entry.base_salary + entry.commission
    base = (net * entry.base_salary / paid).quantize(CENT, ROUND_HALF_UP) if paid > 0 else net
    return {
        "base_salary": base,
        "commission": net - base,
        "zus": entry.final_zus,
        "tax": entry.final_tax,
        "other": entry.other,
    }


def approve(payroll: PayrollMonth, user: User, replace_costs: bool = False) -> PayrollMonth:
    """Writes one staff cost per paid person and locks the month's sales. Needs every visit of
    the month closed or cancelled; typed-in staff costs are replaced only with
    ``replace_costs``."""
    with transaction.atomic():
        payroll = PayrollMonth.objects.select_for_update().get(pk=payroll.pk)
        if payroll.status == PayrollStatus.APPROVED:
            raise ValidationError(_("This month is already approved."))
        recalculate(payroll)
        if open_visits(payroll.tenant, payroll.month):
            raise ValidationError(_("Close or cancel the month's visits first."))
        entries = list(payroll.entries.select_related("staff_member", "staff_cost"))
        if (typed := costs_to_replace(payroll, entries)) and not replace_costs:
            raise CostsToReplace(
                {
                    "detail": _("These people already have staff costs typed in for the month."),
                    "people": [str(cost.staff_member) for cost in typed],
                }
            )
        for entry in entries:
            if entry.cost == 0 and entry.staff_cost is None:
                continue
            cost = (
                entry.staff_cost
                or StaffCost.objects.for_tenant(payroll.tenant)
                .filter(staff_member=entry.staff_member, month=payroll.month)
                .first()
                or StaffCost(
                    tenant=payroll.tenant, staff_member=entry.staff_member, month=payroll.month
                )
            )
            for name, value in staff_cost_amounts(entry).items():
                setattr(cost, name, value)
            cost.save()
            if entry.staff_cost_id != cost.pk:
                entry.staff_cost = cost
                entry.save()
        payroll.status = PayrollStatus.APPROVED
        payroll.approved_at = timezone.now()
        payroll.approved_by = user
        payroll.save()
    return payroll


def reopen(payroll: PayrollMonth) -> PayrollMonth:
    """Unlocks the month and its sales; its staff costs stay until it is approved again."""
    with transaction.atomic():
        payroll = PayrollMonth.objects.select_for_update().get(pk=payroll.pk)
        if payroll.status != PayrollStatus.APPROVED:
            raise ValidationError(_("This month is not approved."))
        payroll.status = PayrollStatus.DRAFT
        payroll.approved_at = None
        payroll.approved_by = None
        payroll.save()
    return payroll
