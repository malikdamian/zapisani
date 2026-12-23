"""Files for the accountant (FIN-7): the filtered lists as XLSX or CSV.

XLSX keeps amounts as numbers and dates as dates. CSV is written for Polish Excel: ";" between
values, a decimal comma and UTF-8 with a byte order mark, so it opens with a double click.
"""

import calendar
import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from django.db import models
from django.db.models import Model, QuerySet
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from django.utils.translation import pgettext
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from core.models import User

from .models import Expense, ExpenseCategory, PaymentMethod, Revenue, VatRate

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_TYPE = "text/csv; charset=utf-8"
MONEY_FORMAT = "#,##0.00"
DATE_FORMAT = "dd.mm.yyyy"
# Text starting with these would run as a formula in a spreadsheet (CSV injection).
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

type Cell = str | Decimal | date | None


class FileType(models.TextChoices):
    XLSX = "xlsx", "XLSX"
    CSV = "csv", "CSV"


@dataclass(frozen=True)
class Column:
    header: str
    kind: Literal["text", "date", "money"] = "text"
    width: int = 14


@dataclass(frozen=True)
class Table:
    title: str
    file_name: str
    columns: list[Column]
    rows: list[list[Cell]]
    # Sums of the money columns, shown under the rows in XLSX only.
    totals: list[Cell]


def file_response(content: bytes, *, name: str, file_type: str) -> HttpResponse:
    response = HttpResponse(content, content_type=XLSX_TYPE if file_type == "xlsx" else CSV_TYPE)
    response["Content-Disposition"] = content_disposition_header(
        as_attachment=True, filename=f"{name}.{file_type}"
    )
    return response


def table_file(table: Table, *, file_type: str) -> bytes:
    return table_xlsx(table) if file_type == FileType.XLSX else table_csv(table)


def table_xlsx(table: Table) -> bytes:
    return tables_xlsx([table])


def tables_xlsx(tables: Iterable[Table]) -> bytes:
    """One file with a sheet per table."""
    workbook = Workbook()
    assert workbook.active is not None
    workbook.remove(workbook.active)
    for table in tables:
        _write_sheet(workbook.create_sheet(table.title), table)
    return save(workbook)


def _write_sheet(sheet: Worksheet, table: Table) -> None:
    sheet.append([column.header for column in table.columns])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in table.rows:
        write_row(sheet, table.columns, row)
    if table.rows and table.totals:
        write_row(sheet, table.columns, table.totals, bold=True)
    for index, column in enumerate(table.columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = column.width
    sheet.freeze_panes = "A2"


def write_row(
    sheet: Worksheet, columns: Sequence[Column], values: Sequence[Cell], *, bold: bool = False
) -> None:
    row = sheet.max_row + 1
    for index, (column, value) in enumerate(zip(columns, values, strict=True), start=1):
        cell = sheet.cell(row=row, column=index)
        cell.value = value
        if isinstance(value, str):
            # openpyxl reads text starting with "=" as a formula; people's text stays text.
            cell.data_type = "s"
        elif column.kind == "money":
            cell.number_format = MONEY_FORMAT
        elif column.kind == "date":
            cell.number_format = DATE_FORMAT
        if bold:
            cell.font = Font(bold=True)


def save(workbook: Workbook) -> bytes:
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def table_csv(table: Table) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow([column.header for column in table.columns])
    writer.writerows([csv_value(value) for value in row] for row in table.rows)
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def csv_value(value: Cell) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}".replace(".", ",")
    if isinstance(value, date):
        return value.isoformat()
    return "'" + value if value.startswith(FORMULA_START) else value


def header(model: type[Model], name: str) -> str:
    """The field's Polish name, as in the forms."""
    field = model._meta.get_field(name)
    assert isinstance(field, models.Field)
    return capfirst(str(field.verbose_name))


def person(user: User | None) -> str:
    return "" if user is None else user.get_full_name() or user.email


def money_total(rows: Iterable[list[Cell]], index: int) -> Decimal:
    total = Decimal(0)
    for row in rows:
        value = row[index]
        if isinstance(value, Decimal):
            total += value
    return total


def expense_table(expenses: QuerySet[Expense]) -> Table:
    columns = [
        Column(header(Expense, "date"), "date", 12),
        Column(header(ExpenseCategory, "group"), width=22),
        Column(header(Expense, "category"), width=30),
        Column(header(Expense, "supplier"), width=24),
        Column(header(Expense, "description"), width=36),
        Column(header(Expense, "payment_method")),
        Column(header(Expense, "vat_rate"), width=10),
        Column(header(Expense, "net_amount"), "money"),
        Column("VAT", "money", 12),
        Column(header(Expense, "gross_amount"), "money"),
        Column(header(Expense, "created_by"), width=22),
    ]
    rows: list[list[Cell]] = [
        [
            expense.date,
            expense.category.group.name,
            expense.category.name,
            expense.supplier,
            expense.description,
            str(PaymentMethod(expense.payment_method).label),
            str(VatRate(expense.vat_rate).label) if expense.vat_rate else "",
            expense.net_amount,
            expense.vat_amount,
            expense.gross_amount,
            person(expense.created_by),
        ]
        for expense in expenses.select_related("category__group", "created_by")
        .prefetch_related(None)
        .order_by("date", "pk")
    ]
    totals: list[Cell] = [_("Total"), *[None] * 6]
    totals += [money_total(rows, 7), money_total(rows, 8), money_total(rows, 9), None]
    return Table(_("Expenses"), pgettext("file name", "expenses"), columns, rows, totals)


def revenue_table(revenue: QuerySet[Revenue]) -> Table:
    columns = [
        Column(header(Revenue, "date"), "date", 12),
        Column(header(Revenue, "is_whole_month"), width=12),
        Column(header(Revenue, "source"), width=24),
        Column(header(Revenue, "gross_amount"), "money"),
        Column(header(Revenue, "purchase_cost"), "money"),
        Column(_("Margin"), "money"),
        Column(header(Revenue, "payment_method")),
        Column(header(Revenue, "note"), width=36),
        Column(header(Revenue, "created_by"), width=22),
    ]
    rows: list[list[Cell]] = [
        [
            entry.date,
            _("Yes") if entry.is_whole_month else "",
            entry.source.name,
            entry.gross_amount,
            entry.purchase_cost,
            entry.margin,
            str(PaymentMethod(entry.payment_method).label) if entry.payment_method else "",
            entry.note,
            person(entry.created_by),
        ]
        for entry in revenue.select_related("source", "created_by").order_by("date", "pk")
    ]
    totals: list[Cell] = [_("Total"), None, None]
    totals += [money_total(rows, 3), money_total(rows, 4), money_total(rows, 5), None, None, None]
    return Table(_("Revenue"), pgettext("file name", "revenue"), columns, rows, totals)


def period_name(prefix: str, after: date | None, before: date | None) -> str:
    """ "koszty-2026-11", "koszty-2026-01-2026-12" for whole months, else the days."""
    if after is None or before is None:
        return prefix
    last_day = calendar.monthrange(before.year, before.month)[1]
    if after.day == 1 and before.day == last_day:
        start, end = after.strftime("%Y-%m"), before.strftime("%Y-%m")
        return f"{prefix}-{start}" if start == end else f"{prefix}-{start}-{end}"
    return f"{prefix}-{after.isoformat()}-{before.isoformat()}"
