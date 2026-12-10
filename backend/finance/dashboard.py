"""The finance dashboard (FIN-6): revenue, costs and what is left, for whole months.

Whole-month revenue and staff costs cannot be split into days, so periods are whole months.
Only what the lists show counts: archived entries do not, and recurring expenses only once
confirmed (an entry waiting for confirmation is not an expense yet).
"""

import calendar
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypedDict

from django.db.models import DecimalField, F, QuerySet, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth

from core.models import Tenant
from staff.models import StaffMember

from .models import Expense, ExpenseGroup, Revenue, RevenueSource, StaffCost
from .recurring import add_months

MONEY = DecimalField(max_digits=12, decimal_places=2)
ZERO = Decimal(0)


@dataclass(frozen=True)
class Period:
    """From the first day of ``start`` to the last day of the month of ``end``, or to ``until``
    while the period is in progress."""

    start: date
    end: date
    until: date | None = None

    @property
    def last_day(self) -> date:
        if self.until:
            return self.until
        return self.end.replace(day=calendar.monthrange(self.end.year, self.end.month)[1])

    @property
    def months(self) -> list[date]:
        count = (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1
        return [add_months(self.start, offset) for offset in range(count)]

    def year_before(self) -> Period:
        return Period(add_months(self.start, -12), add_months(self.end, -12))

    def up_to(self, today: date) -> Period:
        """The period up to today if it is in progress: later days have nothing to count yet."""
        if self.start <= today <= self.last_day:
            return replace(self, until=today)
        return self

    def compared(self) -> Period:
        """What the period is compared with: one month with the month before (a new salon has no
        year-earlier data), longer periods with the same months a year earlier. A period in
        progress is compared up to the same day."""
        months = -1 if self.start == self.end else -12
        return Period(
            add_months(self.start, months),
            add_months(self.end, months),
            self.until and add_months(self.until, months),
        )


class Totals(TypedDict):
    revenue: Decimal
    expenses: Decimal
    profit: Decimal
    margin: Decimal | None


def revenue_in(tenant: Tenant, period: Period) -> QuerySet[Revenue]:
    return Revenue.objects.for_tenant(tenant).filter(
        is_archived=False, date__range=(period.start, period.last_day)
    )


def expenses_in(tenant: Tenant, period: Period) -> QuerySet[Expense]:
    return Expense.objects.for_tenant(tenant).filter(
        is_archived=False, date__range=(period.start, period.last_day)
    )


def staff_costs_in(tenant: Tenant, period: Period) -> QuerySet[StaffCost]:
    return StaffCost.objects.for_tenant(tenant).filter(month__range=(period.start, period.last_day))


def staff_cost_total() -> Any:
    first, *rest = StaffCost.AMOUNT_FIELDS
    total: Any = F(first)
    for field in rest:
        total += F(field)
    return total


def _sum(queryset: QuerySet[Any], expression: Any) -> Decimal:
    result: Decimal = queryset.aggregate(
        total=Coalesce(Sum(expression), Value(ZERO), output_field=MONEY)
    )["total"]
    return result


def by_month(queryset: QuerySet[Any], field: str, expression: Any) -> dict[date, Decimal]:
    rows = (
        queryset.order_by()
        .annotate(period_month=TruncMonth(field))
        .values("period_month")
        .annotate(total=Sum(expression))
        .values_list("period_month", "total")
    )
    return dict(rows)


def margin(revenue: Decimal, profit: Decimal) -> Decimal | None:
    """What is left as a percentage of revenue, to one decimal place; empty without revenue."""
    if not revenue:
        return None
    return (profit * 100 / revenue).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def totals(tenant: Tenant, period: Period, *, with_staff_costs: bool) -> Totals:
    revenue = _sum(revenue_in(tenant, period), "gross_amount")
    expenses = _sum(expenses_in(tenant, period), "gross_amount")
    if with_staff_costs:
        expenses += _sum(staff_costs_in(tenant, period), staff_cost_total())
    profit = revenue - expenses
    return {
        "revenue": revenue,
        "expenses": expenses,
        "profit": profit,
        "margin": margin(revenue, profit),
    }


def monthly(tenant: Tenant, period: Period, *, with_staff_costs: bool) -> list[dict[str, Any]]:
    """Revenue, expenses and profit of each month, and of the same month a year earlier."""
    before = period.year_before()
    full = Period(before.start, period.end)
    revenue = by_month(revenue_in(tenant, full), "date", "gross_amount")
    expenses = by_month(expenses_in(tenant, full), "date", "gross_amount")
    if with_staff_costs:
        staff = by_month(staff_costs_in(tenant, full), "month", staff_cost_total())
        expenses = {
            month: expenses.get(month, ZERO) + staff.get(month, ZERO)
            for month in expenses.keys() | staff.keys()
        }
    rows = []
    for month in period.months:
        earlier = add_months(month, -12)
        row: dict[str, Any] = {"month": month}
        for prefix, day in (("", month), ("previous_", earlier)):
            month_revenue = revenue.get(day, ZERO)
            month_expenses = expenses.get(day, ZERO)
            row[f"{prefix}revenue"] = month_revenue
            row[f"{prefix}expenses"] = month_expenses
            row[f"{prefix}profit"] = month_revenue - month_expenses
        rows.append(row)
    return rows


def expense_groups(
    tenant: Tenant, period: Period, *, with_staff_costs: bool
) -> list[dict[str, Any]]:
    """Groups and categories with expenses in the period, the largest first.

    The "Pracownicy" group is counted from the staff costs, without categories.
    """
    by_category = dict(
        expenses_in(tenant, period)
        .order_by()
        .values("category")
        .annotate(total=Sum("gross_amount"))
        .values_list("category", "total")
    )
    groups: list[dict[str, Any]] = []
    for group in ExpenseGroup.objects.for_tenant(tenant).prefetch_related("categories"):
        if group.is_system:
            if not with_staff_costs:
                continue
            categories = staff_members(tenant, period)
            total = sum((row["total"] for row in categories), ZERO)
        else:
            categories = [
                {"id": category.pk, "name": category.name, "total": by_category[category.pk]}
                for category in group.categories.all()
                if category.pk in by_category
            ]
            categories.sort(key=lambda row: row["total"], reverse=True)
            total = sum((row["total"] for row in categories), ZERO)
        if total:
            groups.append(
                {
                    "id": group.pk,
                    "name": group.name,
                    "is_system": group.is_system,
                    "total": total,
                    "categories": categories,
                }
            )
    groups.sort(key=lambda row: row["total"], reverse=True)
    return groups


def staff_members(tenant: Tenant, period: Period) -> list[dict[str, Any]]:
    """The "Pracownicy" group by person, the largest first."""
    by_person: dict[int, Decimal] = dict(
        staff_costs_in(tenant, period)
        .order_by()
        .values("staff_member")
        .annotate(amount=Sum(staff_cost_total()))
        .values_list("staff_member", "amount")
    )
    people: list[dict[str, Any]] = [
        {"id": person.pk, "name": str(person), "total": by_person[person.pk]}
        for person in StaffMember.objects.for_tenant(tenant).filter(pk__in=by_person)
        if by_person[person.pk]
    ]
    people.sort(key=lambda row: (-row["total"], row["name"]))
    return people


def revenue_sources(tenant: Tenant, period: Period) -> list[dict[str, Any]]:
    """Sources with revenue in the period, the largest first."""
    by_source = dict(
        revenue_in(tenant, period)
        .order_by()
        .values("source")
        .annotate(total=Sum("gross_amount"))
        .values_list("source", "total")
    )
    sources: list[dict[str, Any]] = [
        {"id": source.pk, "name": source.name, "total": by_source[source.pk]}
        for source in RevenueSource.objects.for_tenant(tenant)
        if source.pk in by_source
    ]
    sources.sort(key=lambda row: row["total"], reverse=True)
    return sources
