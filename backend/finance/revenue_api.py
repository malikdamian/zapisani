"""Revenue sources and revenue (FIN-5). Reading needs view_finance, changes manage_finance."""

from decimal import Decimal
from typing import Any

from django.db import models
from django.db.models import Count, F, QuerySet, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryUserSerializer,
    HistoryViewSetMixin,
    OrderedViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.ordering import next_position
from core.permissions import current_membership

from .api import FINANCE_PERMISSIONS
from .exports import revenue_table
from .exports_api import EXPORT_PERMISSIONS, FILE_RESPONSES, ExportQuerySerializer, list_export
from .filters import RevenueFilter
from .models import PaymentMethod, Revenue, RevenueSource


class RevenueSourceSerializer(TenantScopedModelSerializer[RevenueSource]):
    is_system = serializers.BooleanField(
        read_only=True, help_text="Checkout writes to it (ADR 009): it cannot be archived."
    )

    class Meta:
        model = RevenueSource
        fields = ["id", "name", "tracks_purchase_cost", "position", "is_archived", "is_system"]
        read_only_fields = ["position"]
        extra_kwargs = {
            "tracks_purchase_cost": {
                "help_text": "Revenue from this source can store the purchase cost of the sold "
                "products, to show the margin."
            },
        }

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = RevenueSource.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A source with this name already exists."))
        return name

    def validate_is_archived(self, is_archived: bool) -> bool:
        if is_archived and self.instance is not None and self.instance.is_system:
            raise serializers.ValidationError(
                _("Checkout writes to this source, so it cannot be archived.")
            )
        return is_archived


class RevenueSourceViewSet(
    TenantScopedViewSetMixin[RevenueSource],
    HistoryViewSetMixin[RevenueSource],
    PartialUpdateMixin[RevenueSource],
    OrderedViewSetMixin[RevenueSource],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[RevenueSource],
):
    """Revenue sources in the order people set. Archived, never deleted."""

    queryset = RevenueSource.objects.all()
    serializer_class = RevenueSourceSerializer
    permission_classes = FINANCE_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[RevenueSource]) -> None:
        tenant = current_membership(self.request).tenant
        siblings = RevenueSource.objects.for_tenant(tenant)
        serializer.save(tenant=tenant, position=next_position(siblings))

    def siblings(self, item: RevenueSource) -> QuerySet[RevenueSource]:
        return RevenueSource.objects.for_tenant(item.tenant)


class RevenueSaleSerializer(serializers.Serializer[Any]):
    """The checkout an entry comes from, for "Z rozliczenia wizyty" with a link."""

    id = serializers.IntegerField()
    booking = serializers.IntegerField(source="booking_id", allow_null=True)
    client = serializers.IntegerField(source="client_id", allow_null=True)
    client_name = serializers.SerializerMethodField()
    performed_on = serializers.DateField(help_text="The day of the visit.")
    items = serializers.SerializerMethodField(help_text="Names of what was sold.")
    cash_received = serializers.SerializerMethodField(
        help_text="What the client handed over in cash, when it was typed (Kasa, FIX-7)."
    )
    cash_change = serializers.SerializerMethodField()

    def get_client_name(self, sale: Any) -> str | None:
        return str(sale.client) if sale.client else None

    def get_items(self, sale: Any) -> list[str]:
        return [item.name for item in sale.items.all()]

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_cash_received(self, sale: Any) -> str | None:
        cash = _cash_payment(sale)
        return _amount(cash.cash_received) if cash else None

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_cash_change(self, sale: Any) -> str | None:
        cash = _cash_payment(sale)
        return _amount(cash.change) if cash else None


def _amount(value: Decimal) -> str:
    """As DecimalField writes it, so the method fields read like the others."""
    return f"{value:.2f}"


def _cash_payment(sale: Any) -> Any:
    """A sale has at most one cash payment: its two methods differ."""
    return next(
        (payment for payment in sale.payments.all() if payment.cash_received is not None), None
    )


# Entries with their sale, its client and its items, for ``RevenueSaleSerializer``.
SALE_RELATED = ("sale__client",)
SALE_PREFETCH = ("sale__items", "sale__payments")


def refuse_sale_entry(entry: Revenue | None) -> None:
    """Entries written by checkout change only with their sale (ADR 009)."""
    if entry is not None and entry.sale_id is not None:
        raise serializers.ValidationError(
            _("This entry comes from a checkout. Correct the checkout instead.")
        )


class RevenueSerializer(TenantScopedModelSerializer[Revenue]):
    margin = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
        allow_null=True,
        help_text="The gross amount minus the purchase cost, when the cost is known.",
    )
    created_by = HistoryUserSerializer(read_only=True, allow_null=True)
    sale_info = RevenueSaleSerializer(source="sale", read_only=True, allow_null=True)

    class Meta:
        model = Revenue
        fields = [
            "id",
            "date",
            "is_whole_month",
            "source",
            "gross_amount",
            "purchase_cost",
            "margin",
            "payment_method",
            "note",
            "is_archived",
            "sale",
            "sale_info",
            "created_by",
            "created_at",
        ]
        read_only_fields = ["sale", "created_at"]
        extra_kwargs = {
            "date": {"help_text": "For a whole month, any day of it; saved as the first day."},
            "purchase_cost": {"help_text": "Only for sources that record the purchase cost."},
            "sale": {"help_text": "Set when checkout wrote the entry: it is read-only."},
        }

    def validate_source(self, source: RevenueSource) -> RevenueSource:
        if source.is_archived and (self.instance is None or self.instance.source_id != source.pk):
            raise serializers.ValidationError(_("This source is archived."))
        return source

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance
        refuse_sale_entry(instance)
        current: dict[str, Any] = (
            {
                "date": instance.date,
                "is_whole_month": instance.is_whole_month,
                "source": instance.source,
                "purchase_cost": instance.purchase_cost,
            }
            if instance is not None
            else {"is_whole_month": False, "purchase_cost": None}
        )
        values = current | attrs
        if values["is_whole_month"] and {"date", "is_whole_month"} & attrs.keys():
            attrs["date"] = values["date"].replace(day=1)
        source: RevenueSource = values["source"]
        if (
            values["purchase_cost"] is not None
            and not source.tracks_purchase_cost
            and {"purchase_cost", "source"} & attrs.keys()
        ):
            raise serializers.ValidationError(
                {"purchase_cost": _("This source does not record the purchase cost.")}
            )
        return attrs


class RevenueSourceTotalsSerializer(serializers.Serializer[dict[str, Any]]):
    source_id = serializers.IntegerField(source="source")
    count = serializers.IntegerField()
    gross_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    purchase_cost_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    margin_total = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="The margin of the revenue with a known purchase cost.",
    )


class RevenuePaymentTotalsSerializer(serializers.Serializer[dict[str, Any]]):
    payment_method = serializers.ChoiceField(
        choices=PaymentMethod.choices, allow_blank=True, help_text="Empty when not given."
    )
    count = serializers.IntegerField()
    gross_total = serializers.DecimalField(max_digits=12, decimal_places=2)


class RevenueSummarySerializer(serializers.Serializer[dict[str, Any]]):
    count = serializers.IntegerField()
    gross_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    purchase_cost_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    margin_total = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="The margin of the revenue with a known purchase cost.",
    )
    sources = RevenueSourceTotalsSerializer(many=True, help_text="In the order of the sources.")
    payment_methods = RevenuePaymentTotalsSerializer(
        many=True,
        help_text="Only the methods with revenue: cash, card, transfer, BLIK, then not given.",
    )


def revenue_totals() -> dict[str, Any]:
    zero = Value(Decimal(0))
    money = models.DecimalField(max_digits=12, decimal_places=2)
    return {
        "count": Count("pk"),
        "gross_total": Coalesce(Sum("gross_amount"), zero),
        "purchase_cost_total": Coalesce(Sum("purchase_cost"), zero),
        "margin_total": Coalesce(
            Sum(F("gross_amount") - F("purchase_cost")), zero, output_field=money
        ),
    }


class RevenueViewSet(
    TenantScopedViewSetMixin[Revenue],
    HistoryViewSetMixin[Revenue],
    PartialUpdateMixin[Revenue],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Revenue],
):
    """Revenue, newest first. Archived instead of deleted; filter with ``is_archived=false``."""

    queryset = Revenue.objects.select_related("created_by", *SALE_RELATED).prefetch_related(
        *SALE_PREFETCH
    )
    serializer_class = RevenueSerializer
    permission_classes = FINANCE_PERMISSIONS
    filter_backends = [DjangoFilterBackend]
    filterset_class = RevenueFilter

    def perform_create(self, serializer: BaseSerializer[Revenue]) -> None:
        membership = current_membership(self.request)
        serializer.save(tenant=membership.tenant, created_by=membership.user)

    @extend_schema(responses=RevenueSummarySerializer, filters=True)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        """Totals of the revenue that the same filters return, also for each source."""
        revenue = self.filter_queryset(self.get_queryset()).select_related(None)
        totals = revenue.aggregate(**revenue_totals())
        totals["sources"] = list(
            revenue.order_by()
            .values("source")
            .annotate(**revenue_totals())
            .order_by("source__position", "source")
        )
        methods = [*PaymentMethod.values, ""]
        totals["payment_methods"] = sorted(
            revenue.order_by()
            .values("payment_method")
            .annotate(count=Count("pk"), gross_total=Sum("gross_amount")),
            key=lambda row: methods.index(row["payment_method"]),
        )
        return Response(RevenueSummarySerializer(totals).data)

    @extend_schema(parameters=[ExportQuerySerializer], responses=FILE_RESPONSES, filters=True)
    @action(detail=False, methods=["get"], permission_classes=EXPORT_PERMISSIONS)
    def export(self, request: Request) -> HttpResponse:
        """The revenue that the same filters return, as an XLSX or CSV file."""
        return list_export(request, revenue_table(self.filter_queryset(self.get_queryset())))
