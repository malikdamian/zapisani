"""The finance dashboard (FIN-6). Needs view_finance; staff costs count only with
view_all_earnings, because their totals show pay."""

from typing import Any

from django.http import HttpResponse
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.models import Perm, Tenant
from core.permissions import HasPerm, current_membership

from . import dashboard
from .dashboard import Period
from .exports import FileType, file_response
from .exports_api import EXPORT_PERMISSIONS, XLSX_RESPONSE, YearQuerySerializer
from .recurring import tenant_today
from .staff_costs_api import MonthField, money
from .year_summary import year_summary, year_summary_xlsx

MAX_MONTHS = 36


class PeriodQuerySerializer(serializers.Serializer[dict[str, Any]]):
    start = MonthField(help_text="The first month.")
    end = MonthField(help_text="The last month (the same as the first one for one month).")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        period = Period(attrs["start"], attrs["end"])
        if period.end < period.start:
            raise serializers.ValidationError(
                {"end": _("The last month cannot be before the first one.")}
            )
        if len(period.months) > MAX_MONTHS:
            raise serializers.ValidationError(
                {"end": _("Choose at most %(count)d months.") % {"count": MAX_MONTHS}}
            )
        return {"period": period}


class TotalsSerializer(serializers.Serializer[dict[str, Any]]):
    revenue = money()
    expenses = money()
    profit = money(help_text="Revenue minus expenses: what is left.")
    margin = serializers.DecimalField(
        max_digits=12,
        decimal_places=1,
        read_only=True,
        allow_null=True,
        help_text="The profit as a percentage of revenue; empty without revenue.",
    )


class ComparisonSerializer(serializers.Serializer[dict[str, Any]]):
    start = MonthField()
    end = MonthField()
    until = serializers.DateField(
        allow_null=True, help_text="The last day counted when the period is in progress."
    )


class DashboardCategorySerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField()
    name = serializers.CharField()
    total = money()


class DashboardGroupSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField()
    name = serializers.CharField()
    is_system = serializers.BooleanField(
        help_text="The staff costs group: its rows are people, not categories."
    )
    total = money()
    categories = DashboardCategorySerializer(many=True, help_text="The largest first.")


class DashboardSourceSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField()
    name = serializers.CharField()
    total = money()


class DashboardSummarySerializer(serializers.Serializer[dict[str, Any]]):
    start = MonthField()
    end = MonthField()
    until = serializers.DateField(
        allow_null=True,
        help_text="Today, when the period is in progress: the totals count up to this day.",
    )
    includes_staff_costs = serializers.BooleanField(
        help_text="False without view_all_earnings: staff costs are left out of every amount."
    )
    totals = TotalsSerializer()
    previous = TotalsSerializer(help_text="The totals of the comparison period.")
    comparison = ComparisonSerializer(
        help_text="One month is compared with the month before, longer periods with the same "
        "months a year earlier; a period in progress up to the same day."
    )
    expense_groups = DashboardGroupSerializer(
        many=True, help_text="Groups with expenses in the period, the largest first."
    )
    revenue_sources = DashboardSourceSerializer(
        many=True, help_text="Sources with revenue in the period, the largest first."
    )


class DashboardMonthSerializer(serializers.Serializer[dict[str, Any]]):
    month = MonthField()
    revenue = money()
    expenses = money()
    profit = money()
    previous_revenue = money(help_text="The same month a year earlier.")
    previous_expenses = money(help_text="The same month a year earlier.")
    previous_profit = money(help_text="The same month a year earlier.")


class DashboardMonthlySerializer(serializers.Serializer[dict[str, Any]]):
    months = DashboardMonthSerializer(many=True)


class DashboardViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE)]

    def _query(self, request: Request) -> tuple[Tenant, Period, bool]:
        query = PeriodQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        membership = current_membership(request)
        with_staff_costs = Perm.VIEW_ALL_EARNINGS in membership.permissions
        return membership.tenant, query.validated_data["period"], with_staff_costs

    @extend_schema(parameters=[PeriodQuerySerializer], responses=DashboardSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        """Totals, the comparison period, expenses by group and revenue by source."""
        tenant, period, with_staff_costs = self._query(request)
        period = period.up_to(tenant_today(tenant))
        compared = period.compared()
        data = {
            "start": period.start,
            "end": period.end,
            "until": period.until,
            "includes_staff_costs": with_staff_costs,
            "totals": dashboard.totals(tenant, period, with_staff_costs=with_staff_costs),
            "previous": dashboard.totals(tenant, compared, with_staff_costs=with_staff_costs),
            "comparison": {"start": compared.start, "end": compared.end, "until": compared.until},
            "expense_groups": dashboard.expense_groups(
                tenant, period, with_staff_costs=with_staff_costs
            ),
            "revenue_sources": dashboard.revenue_sources(tenant, period),
        }
        return Response(DashboardSummarySerializer(data).data)

    @extend_schema(parameters=[PeriodQuerySerializer], responses=DashboardMonthlySerializer)
    @action(detail=False, methods=["get"])
    def monthly(self, request: Request) -> Response:
        """Each month of the period, with the same month a year earlier, for the chart."""
        tenant, period, with_staff_costs = self._query(request)
        months = dashboard.monthly(tenant, period, with_staff_costs=with_staff_costs)
        return Response(DashboardMonthlySerializer({"months": months}).data)

    @extend_schema(parameters=[YearQuerySerializer], responses=XLSX_RESPONSE)
    @action(
        detail=False,
        methods=["get"],
        url_path="year-summary",
        permission_classes=EXPORT_PERMISSIONS,
    )
    def year_summary(self, request: Request) -> HttpResponse:
        """The year as an XLSX sheet: months in columns, sources, groups and categories in rows."""
        query = YearQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        year = query.validated_data["year"]
        membership = current_membership(request)
        rows = year_summary(
            membership.tenant,
            year,
            with_staff_costs=Perm.VIEW_ALL_EARNINGS in membership.permissions,
        )
        return file_response(
            year_summary_xlsx(rows, year),
            name=f"{pgettext('file name', 'summary')}-{year}",
            file_type=FileType.XLSX,
        )
