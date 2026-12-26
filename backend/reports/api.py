"""Raporty (REP-1). Reports need view_finance and commission also view_all_earnings; the files
also need export_data, like the other files for the accountant."""

import datetime as dt
from decimal import Decimal
from typing import Any

from django.db import models
from django.http import HttpResponse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, pgettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import BookingSource
from core.models import Perm
from core.permissions import HasPerm, current_membership
from finance.exports import Column, Table, file_response, table_xlsx
from finance.exports_api import XLSX_RESPONSE
from finance.recurring import tenant_today
from sales.models import SaleMethod

from .reports import (
    NO_RATE,
    VOUCHER_SALES,
    AddOnRow,
    MethodRow,
    Period,
    PeriodKind,
    PersonRow,
    ServiceRow,
    ServicesReport,
    SourceRow,
    last_month,
    payments_report,
    people_report,
    period_of,
    services_report,
    sources_report,
)

PERMISSIONS: list[type[BasePermission]] = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE)]
EXPORT_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.VIEW_FINANCE, Perm.EXPORT_DATA),
]


class ReportKind(models.TextChoices):
    PEOPLE = "people", gettext_lazy("People")
    SERVICES = "services", gettext_lazy("Services")
    PAYMENTS = "payments", gettext_lazy("Payments and VAT")
    SOURCES = "sources", gettext_lazy("Visits by source")


def money(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=12, decimal_places=2, **kwargs)


class ReportQuerySerializer(serializers.Serializer[dict[str, Any]]):
    period = serializers.ChoiceField(choices=PeriodKind.choices, default=PeriodKind.MONTH)
    date = serializers.DateField(required=False, help_text="Any day of the month or year; today.")


class ExportQuerySerializer(ReportQuerySerializer):
    report = serializers.ChoiceField(choices=ReportKind.choices)


class PeriodSerializer(serializers.Serializer[Period]):
    kind = serializers.ChoiceField(choices=PeriodKind.choices)
    start = serializers.DateField()
    last_day = serializers.DateField()


class PersonRowSerializer(serializers.Serializer[PersonRow]):
    staff_member = serializers.IntegerField(source="person.pk", allow_null=True)
    name = serializers.CharField(source="person.__str__", allow_null=True)
    color = serializers.CharField(source="person.color", allow_null=True)
    visits = serializers.IntegerField()
    services = serializers.IntegerField()
    revenue = money(help_text="Services and their add-ons.")
    average = money(help_text="Revenue per visit.")
    commission = money(allow_null=True, help_text="Empty without view_all_earnings.")
    no_shows = serializers.IntegerField()

    def to_representation(self, instance: PersonRow) -> dict[str, Any]:
        data = super().to_representation(instance)
        if not self.context.get("earnings"):
            data["commission"] = None
        return data


class PeopleReportSerializer(serializers.Serializer[dict[str, Any]]):
    period = PeriodSerializer()
    rows = PersonRowSerializer(many=True)
    total = PersonRowSerializer()


class ServiceRowSerializer(serializers.Serializer[ServiceRow]):
    service = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    category = serializers.IntegerField(allow_null=True)
    category_name = serializers.CharField()
    count = serializers.IntegerField()
    revenue = money()
    average = money(help_text="Average price.")
    discounts = money()


class AddOnRowSerializer(serializers.Serializer[AddOnRow]):
    add_on = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    count = serializers.IntegerField()
    revenue = money()
    average = money(help_text="Average price.")
    discounts = money()


class ServicesReportSerializer(serializers.Serializer[dict[str, Any]]):
    period = PeriodSerializer()
    rows = ServiceRowSerializer(many=True)
    categories = ServiceRowSerializer(many=True, help_text="The sums of each category.")
    total = ServiceRowSerializer(help_text="Services without add-ons.")
    add_ons = AddOnRowSerializer(many=True)
    add_ons_total = AddOnRowSerializer()
    revenue = money(help_text="Services and add-ons together.")


class MethodRowSerializer(serializers.Serializer[MethodRow]):
    method = serializers.CharField(help_text="Empty for the revenue row.")
    total = money()
    by_rate = serializers.DictField(child=money(), help_text="Gross amount by column of rates.")


class PaymentsReportSerializer(serializers.Serializer[dict[str, Any]]):
    period = PeriodSerializer()
    rates = serializers.ListField(
        child=serializers.CharField(),
        help_text='Columns: VAT rates ("23", "8"), "" without a rate, "voucher" for voucher sales.',
    )
    methods = MethodRowSerializer(many=True)
    revenue = MethodRowSerializer(
        help_text="All methods but vouchers and karnety: the period's revenue."
    )
    vouchers_used = MethodRowSerializer(help_text="Not revenue: it was counted when sold.")
    packages_used = MethodRowSerializer(help_text="Not revenue: it was counted when paid.")
    vouchers_sold_count = serializers.IntegerField()
    vouchers_sold = money()


class SourceTotalSerializer(serializers.Serializer[SourceRow]):
    visits = serializers.IntegerField(help_text="All of them, also cancelled and missed.")
    completed = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    no_shows = serializers.IntegerField()


class SourceRowSerializer(SourceTotalSerializer):
    # `source` is also an attribute of every serializer, which only the types mind.
    source = serializers.ChoiceField(choices=BookingSource.choices)  # type: ignore[assignment]


class SourcesReportSerializer(serializers.Serializer[dict[str, Any]]):
    period = PeriodSerializer()
    rows = SourceRowSerializer(many=True)
    total = SourceTotalSerializer()


class LastMonthQuerySerializer(serializers.Serializer[None]):
    report = serializers.ChoiceField(choices=ReportKind.choices)


class LastMonthSerializer(serializers.Serializer[dict[str, Any]]):
    month = serializers.DateField(
        allow_null=True, help_text="The first day of the latest month with data."
    )


def _label(period: Period) -> str:
    return f"{period.start:%Y}" if period.kind == PeriodKind.YEAR else f"{period.start:%Y-%m}"


def _count(value: int) -> Decimal:
    return Decimal(value)


def people_table(rows: list[PersonRow], total: PersonRow, period: Period, earnings: bool) -> Table:
    columns = [
        Column(_("Person"), width=24),
        Column(_("Visits"), width=10),
        Column(_("Services"), width=10),
        Column(_("Revenue from services"), "money", 20),
        Column(_("Average per visit"), "money", 18),
        *([Column(_("Commission"), "money", 14)] if earnings else []),
        Column(_("No-shows"), width=12),
    ]

    def cells(row: PersonRow, name: str) -> list[Any]:
        commission = [row.commission] if earnings else []
        return [
            name,
            _count(row.visits),
            _count(row.services),
            row.revenue,
            row.average,
            *commission,
            _count(row.no_shows),
        ]

    return Table(
        title=f"{_('People')} {_label(period)}",
        file_name=f"{_('report-people')}-{_label(period)}",
        columns=columns,
        rows=[cells(row, str(row.person)) for row in rows],
        totals=cells(total, _("Total")),
    )


def services_table(report: ServicesReport, period: Period) -> Table:
    def cells(row: ServiceRow | AddOnRow, category: str, name: str) -> list[Any]:
        return [category, name, _count(row.count), row.revenue, row.average, row.discounts]

    rows = [cells(row, row.category_name, row.name) for row in report.rows]
    totals = cells(report.total, _("Total"), "")
    if report.add_ons:
        # Add-ons are not services, so their numbers are never added up together.
        rows.append(cells(report.total, _("Services in total"), ""))
        rows += [cells(row, _("Add-ons"), row.name) for row in report.add_ons]
        rows.append(cells(report.add_ons_total, _("Add-ons in total"), ""))
        discounts = report.total.discounts + report.add_ons_total.discounts
        totals = [_("Total"), "", None, report.revenue, None, discounts]

    return Table(
        title=f"{_('Services')} {_label(period)}",
        file_name=f"{_('report-services')}-{_label(period)}",
        columns=[
            Column(_("Category"), width=22),
            Column(_("Service"), width=30),
            Column(_("Times"), width=10),
            Column(pgettext("report", "Revenue"), "money", 14),
            Column(_("Average price"), "money", 14),
            Column(_("Discounts given"), "money", 16),
        ],
        rows=rows,
        totals=totals,
    )


def sources_table(rows: list[SourceRow], total: SourceRow, period: Period) -> Table:
    def cells(row: SourceRow, name: str) -> list[Any]:
        numbers = (row.visits, row.completed, row.cancelled, row.no_shows)
        return [name, *(_count(number) for number in numbers)]

    labels = dict(BookingSource.choices)
    return Table(
        title=f"{_('Visits by source')} {_label(period)}",
        file_name=f"{_('report-sources')}-{_label(period)}",
        columns=[
            Column(_("Source"), width=24),
            Column(_("Visits"), width=10),
            Column(_("Completed visits"), width=18),
            Column(_("Cancelled visits"), width=18),
            Column(_("No-shows"), width=12),
        ],
        rows=[cells(row, str(labels[row.source])) for row in rows],
        totals=cells(total, _("Total")),
    )


def rate_header(rate: str) -> str:
    if rate == VOUCHER_SALES:
        return _("Voucher sales")
    if rate == NO_RATE:
        return _("Without a VAT rate")
    return _("VAT %(rate)s%%") % {"rate": rate}


def payments_table(period: Period, report: Any) -> Table:
    def cells(name: str, row: MethodRow) -> list[Any]:
        return [name, row.total, *(row.by_rate[rate] for rate in report.rates)]

    labels = dict(SaleMethod.choices)
    rows = [cells(str(labels[row.method]), row) for row in report.methods]
    rows.append(cells(_("Vouchers used"), report.vouchers_used))
    rows.append(cells(_("Karnety used"), report.packages_used))
    rows.append(
        [
            _("Vouchers sold (%(count)s)") % {"count": report.vouchers_sold_count},
            report.vouchers_sold,
            *([None] * len(report.rates)),
        ]
    )
    return Table(
        title=f"{_('Payments and VAT')} {_label(period)}",
        file_name=f"{_('report-payments')}-{_label(period)}",
        columns=[
            Column(_("Payment method"), width=34),
            Column(_("Total"), "money", 14),
            *(Column(rate_header(rate), "money", 16) for rate in report.rates),
        ],
        rows=rows,
        totals=cells(_("Revenue (without vouchers and karnety used)"), report.revenue),
    )


class ReportViewSet(viewsets.ViewSet):
    """Reports of a month or a year."""

    permission_classes = PERMISSIONS

    def _query(self, request: Request, serializer: type[ReportQuerySerializer]) -> dict[str, Any]:
        query = serializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        day: dt.date = query.validated_data.get("date") or tenant_today(tenant)
        return {
            **query.validated_data,
            "tenant": tenant,
            "period": period_of(query.validated_data["period"], day),
            "earnings": current_membership(request).has_perm(Perm.VIEW_ALL_EARNINGS),
        }

    @extend_schema(parameters=[ReportQuerySerializer], responses=PeopleReportSerializer)
    @action(detail=False, methods=["get"])
    def people(self, request: Request) -> Response:
        """Per person: visits, services, revenue, average per visit, commission, no-shows."""
        query = self._query(request, ReportQuerySerializer)
        rows, total = people_report(query["tenant"], query["period"])
        data = {"period": query["period"], "rows": rows, "total": total}
        return Response(PeopleReportSerializer(data, context=query).data)

    @extend_schema(parameters=[ReportQuerySerializer], responses=ServicesReportSerializer)
    @action(detail=False, methods=["get"])
    def services(self, request: Request) -> Response:
        """Per service and category, and per add-on: count, revenue, average price, discounts."""
        query = self._query(request, ReportQuerySerializer)
        report = services_report(query["tenant"], query["period"])
        data = {"period": query["period"], "revenue": report.revenue, **vars(report)}
        return Response(ServicesReportSerializer(data).data)

    @extend_schema(parameters=[ReportQuerySerializer], responses=PaymentsReportSerializer)
    @action(detail=False, methods=["get"])
    def payments(self, request: Request) -> Response:
        """Gross amounts by payment method and VAT rate, and vouchers sold and used."""
        query = self._query(request, ReportQuerySerializer)
        report = payments_report(query["tenant"], query["period"])
        return Response(PaymentsReportSerializer({"period": query["period"], **vars(report)}).data)

    @extend_schema(parameters=[ReportQuerySerializer], responses=SourcesReportSerializer)
    @action(detail=False, methods=["get"])
    def sources(self, request: Request) -> Response:
        """Visits booked in the salon and online: all, completed, cancelled and missed."""
        query = self._query(request, ReportQuerySerializer)
        rows, total = sources_report(query["tenant"], query["period"])
        data = {"period": query["period"], "rows": rows, "total": total}
        return Response(SourcesReportSerializer(data).data)

    @extend_schema(parameters=[LastMonthQuerySerializer], responses=LastMonthSerializer)
    @action(detail=False, methods=["get"], url_path="last-month")
    def last_month(self, request: Request) -> Response:
        """Where a report without data can lead; null when it never had any."""
        query = LastMonthQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        by_visit = query.validated_data["report"] != ReportKind.PAYMENTS
        month = last_month(current_membership(request).tenant, by_visit)
        return Response(LastMonthSerializer({"month": month}).data)

    @extend_schema(parameters=[ExportQuerySerializer], responses=XLSX_RESPONSE)
    @action(detail=False, methods=["get"], permission_classes=EXPORT_PERMISSIONS)
    def export(self, request: Request) -> HttpResponse:
        """One report as an XLSX file with Polish headers."""
        query = self._query(request, ExportQuerySerializer)
        tenant, period = query["tenant"], query["period"]
        if query["report"] == ReportKind.PEOPLE:
            table = people_table(*people_report(tenant, period), period, query["earnings"])
        elif query["report"] == ReportKind.SERVICES:
            table = services_table(services_report(tenant, period), period)
        elif query["report"] == ReportKind.SOURCES:
            table = sources_table(*sources_report(tenant, period), period)
        else:
            table = payments_table(period, payments_report(tenant, period))
        return file_response(table_xlsx(table), name=table.file_name, file_type="xlsx")
