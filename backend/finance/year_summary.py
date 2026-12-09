"""The yearly summary for the accountant (FIN-7), laid out like the salon's Excel sheet.

Months are columns; revenue by source and expenses by group and category are rows, in the order
people set. Every active source and category has a row, even without amounts, so the layout is
the same each year; archived ones only appear with amounts. It counts like the dashboard.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from django.db.models import QuerySet, Sum
from django.db.models.functions import TruncMonth
from django.utils.dates import MONTHS
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from core.models import Tenant

from .dashboard import (
    Period,
    by_month,
    expenses_in,
    margin,
    revenue_in,
    staff_cost_total,
    staff_costs_in,
)
from .exports import MONEY_FORMAT, save
from .models import ExpenseGroup, RevenueSource

type RowKind = Literal["note", "section", "group", "item", "total", "percent", "blank"]


@dataclass(frozen=True)
class SummaryRow:
    kind: RowKind
    label: str = ""
    # One value per month; percentages for the "percent" row.
    values: list[Decimal | None] = field(default_factory=list)
    total: Decimal | None = None


def _zeros() -> list[Decimal]:
    return [Decimal(0)] * 12


def _by_key_and_month(
    queryset: QuerySet[Any], key: str, date_field: str, amount: str
) -> dict[int, list[Decimal]]:
    rows = (
        queryset.order_by()
        .annotate(period_month=TruncMonth(date_field))
        .values(key, "period_month")
        .annotate(total=Sum(amount))
    )
    result: dict[int, list[Decimal]] = defaultdict(_zeros)
    for row in rows:
        result[row[key]][row["period_month"].month - 1] += row["total"]
    return result


def _amounts(kind: RowKind, label: str, values: list[Decimal]) -> SummaryRow:
    return SummaryRow(kind, label, list(values), sum(values, Decimal(0)))


def _add(total: list[Decimal], values: list[Decimal]) -> list[Decimal]:
    return [a + b for a, b in zip(total, values, strict=True)]


def year_summary(tenant: Tenant, year: int, *, with_staff_costs: bool) -> list[SummaryRow]:
    period = Period(date(year, 1, 1), date(year, 12, 1))
    by_source = _by_key_and_month(revenue_in(tenant, period), "source", "date", "gross_amount")
    by_category = _by_key_and_month(expenses_in(tenant, period), "category", "date", "gross_amount")
    staff = _zeros()
    for month, amount in by_month(
        staff_costs_in(tenant, period), "month", staff_cost_total()
    ).items():
        staff[month.month - 1] = amount

    rows: list[SummaryRow] = []
    if not with_staff_costs:
        rows.append(SummaryRow("note", _("Without staff costs: you cannot see pay.")))

    rows.append(SummaryRow("section", _("Revenue")))
    revenue = _zeros()
    for source in RevenueSource.objects.for_tenant(tenant):
        if source.is_archived and source.pk not in by_source:
            continue
        values = by_source.get(source.pk, _zeros())
        rows.append(_amounts("item", source.name, values))
        revenue = _add(revenue, values)
    rows.append(_amounts("total", _("Revenue total"), revenue))

    rows.append(SummaryRow("blank"))
    rows.append(SummaryRow("section", _("Expenses")))
    expenses = _zeros()
    for group in ExpenseGroup.objects.for_tenant(tenant).prefetch_related("categories"):
        if group.is_system:
            if with_staff_costs:
                rows.append(_amounts("group", group.name, staff))
                expenses = _add(expenses, staff)
            continue
        categories = [
            (category, by_category.get(category.pk, _zeros()))
            for category in group.categories.all()
            if category.pk in by_category or not (category.is_archived or group.is_archived)
        ]
        if not categories:
            continue
        group_values = _zeros()
        for _category, values in categories:
            group_values = _add(group_values, values)
        rows.append(_amounts("group", group.name, group_values))
        rows += [_amounts("item", category.name, values) for category, values in categories]
        expenses = _add(expenses, group_values)
    rows.append(_amounts("total", _("Expenses total"), expenses))

    rows.append(SummaryRow("blank"))
    profit = [a - b for a, b in zip(revenue, expenses, strict=True)]
    rows.append(_amounts("total", _("What is left"), profit))
    rows.append(
        SummaryRow(
            "percent",
            _("Margin"),
            [
                margin(month_revenue, month_profit)
                for month_revenue, month_profit in zip(revenue, profit, strict=True)
            ],
            margin(sum(revenue, Decimal(0)), sum(profit, Decimal(0))),
        )
    )
    return rows


def year_summary_xlsx(rows: list[SummaryRow], year: int) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = str(year)
    sheet.append(["", *[capfirst(str(MONTHS[month])) for month in range(1, 13)], _("Total")])
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    for line, row in enumerate(rows, start=2):
        if row.kind == "blank":
            continue
        label = sheet.cell(row=line, column=1, value=row.label)
        label.data_type = "s"
        if row.kind == "note":
            label.font = Font(italic=True)
            continue
        if row.kind == "section":
            label.font = Font(bold=True, size=12)
            continue
        bold = row.kind in ("group", "total", "percent")
        for column, value in enumerate([*row.values, row.total], start=2):
            cell = sheet.cell(row=line, column=column)
            if row.kind == "percent":
                cell.value = None if value is None else value / 100
                cell.number_format = "0.0%"
            else:
                cell.value = value
                cell.number_format = MONEY_FORMAT
            cell.font = Font(bold=bold)
        label.font = Font(bold=bold)
        if row.kind == "item":
            label.alignment = Alignment(indent=1)

    sheet.column_dimensions["A"].width = 36
    for letter in "BCDEFGHIJKLMN":
        sheet.column_dimensions[letter].width = 13
    sheet.freeze_panes = "B2"
    return save(workbook)
