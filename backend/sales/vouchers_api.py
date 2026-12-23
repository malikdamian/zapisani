"""Vouchery (VCH-1). Reading needs ``cash_desk`` or ``view_finance``; adding a paper voucher,
extending and voiding need ``manage_finance``. Vouchers are sold through ``POST /api/sales/``."""

import datetime as dt
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.db import models
from django.db.models import Case, Count, Q, Sum, Value, When
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView

from core.api import PartialUpdateMixin, TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Perm
from core.permissions import current_membership
from core.tenancy import request_membership
from finance.recurring import tenant_today

from .api import VoidSerializer
from .models import SaleItemKind, SaleMethod, Voucher, VoucherKind, VoucherStatus
from .vouchers import code_problem, normalise_code, search, with_status
from .vouchers import void as void_voucher

ZERO = Decimal(0)
EXPIRING_DAYS = 30
STATUS_FILTERS = [*VoucherStatus.choices, ("all", "All")]


class VoucherEvent(models.TextChoices):
    SOLD = "sold", "Sold"
    ADDED = "added", "Added on paper"
    USED = "used", "Used"
    VOIDED = "voided", "Voided"


class VoucherPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        if membership is None:
            return False
        if getattr(view, "action", None) in ("create", "partial_update", "void"):
            return membership.has_perm(Perm.MANAGE_FINANCE)
        if getattr(view, "action", None) == "summary":
            return membership.has_perm(Perm.VIEW_FINANCE)
        return any(
            membership.has_perm(perm)
            for perm in (Perm.CLOSE_VISITS, Perm.CASH_DESK, Perm.VIEW_FINANCE)
        )


def _today(serializer: BaseSerializer[Any]) -> dt.date:
    return tenant_today(current_membership(serializer.context["request"]).tenant)


class VoucherSerializer(TenantScopedModelSerializer[Voucher]):
    status = serializers.SerializerMethodField()
    service_name = serializers.SerializerMethodField()
    buyer_name = serializers.SerializerMethodField()
    sold_on = serializers.DateField(
        source="sale.date", read_only=True, allow_null=True, help_text="Empty for paper vouchers."
    )

    class Meta:
        model = Voucher
        fields = [
            "id",
            "code",
            "kind",
            "value",
            "service",
            "service_name",
            "balance",
            "valid_until",
            "buyer",
            "buyer_name",
            "recipient_name",
            "recipient",
            "status",
            "is_voided",
            "void_reason",
            "sale",
            "sold_on",
            "created_at",
        ]
        read_only_fields = [
            "code",
            "kind",
            "value",
            "service",
            "balance",
            "is_voided",
            "void_reason",
            "sale",
            "created_at",
        ]
        extra_kwargs: dict[str, dict[str, Any]] = {
            "valid_until": {"help_text": "Changing it extends the voucher."}
        }

    @extend_schema_field(serializers.ChoiceField(choices=VoucherStatus.choices))
    def get_status(self, voucher: Voucher) -> str:
        return voucher.status_on(_today(self))

    def get_service_name(self, voucher: Voucher) -> str | None:
        return voucher.service.name if voucher.service else None

    def get_buyer_name(self, voucher: Voucher) -> str | None:
        return str(voucher.buyer) if voucher.buyer else None


class PaperVoucherSerializer(VoucherSerializer):
    """A paper voucher sold before the switch-over: no sale, so no revenue."""

    class Meta(VoucherSerializer.Meta):
        read_only_fields = ["is_voided", "void_reason", "sale", "created_at"]
        extra_kwargs: dict[str, dict[str, Any]] = {
            "code": {"help_text": "The code printed on the paper voucher."},
            "balance": {"required": False, "help_text": "What is left; the value when not sent."},
        }

    def validate_code(self, code: str) -> str:
        code = normalise_code(code)
        problem = code_problem(current_membership(self.context["request"]).tenant, code)
        if problem:
            raise serializers.ValidationError(problem)
        return code

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        kind, service = attrs.get("kind", VoucherKind.AMOUNT), attrs.get("service")
        if (kind == VoucherKind.SERVICE) != (service is not None):
            raise serializers.ValidationError(
                {"service": _("A service voucher needs a service; an amount voucher none.")}
            )
        attrs.setdefault("balance", attrs["value"])
        if attrs["balance"] > attrs["value"]:
            raise serializers.ValidationError(
                {"balance": _("The balance cannot be higher than the value.")}
            )
        return attrs


class VoucherEventSerializer(serializers.Serializer[dict[str, Any]]):
    date = serializers.DateField()
    kind = serializers.ChoiceField(choices=VoucherEvent.choices)
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, allow_null=True, help_text="Below zero for a use."
    )
    methods = serializers.ListField(child=serializers.ChoiceField(choices=SaleMethod.choices))
    services = serializers.ListField(child=serializers.CharField())
    people = serializers.ListField(child=serializers.CharField())
    reason = serializers.CharField(allow_blank=True)


class VoucherDetailSerializer(VoucherSerializer):
    history = serializers.SerializerMethodField(help_text="Oldest first.")

    class Meta(VoucherSerializer.Meta):
        fields = [*VoucherSerializer.Meta.fields, "history"]

    @extend_schema_field(VoucherEventSerializer(many=True))
    def get_history(self, voucher: Voucher) -> list[dict[str, Any]]:
        return [VoucherEventSerializer(event).data for event in voucher_history(voucher)]


def _event(day: dt.date, kind: str, amount: Decimal | None, **extra: Any) -> dict[str, Any]:
    return {
        "date": day,
        "kind": kind,
        "amount": amount,
        "methods": [],
        "services": [],
        "people": [],
        "reason": "",
    } | extra


def voucher_history(voucher: Voucher) -> list[dict[str, Any]]:
    zone = ZoneInfo(voucher.tenant.time_zone)
    sale = voucher.sale
    if sale is not None:
        events = [
            _event(
                sale.date,
                "sold",
                voucher.value,
                methods=[payment.method for payment in sale.payments.all()],
            )
        ]
    else:
        events = [_event(timezone.localdate(voucher.created_at, zone), "added", voucher.value)]
    uses = voucher.uses.filter(sale__is_voided=False).select_related("sale")
    for payment in uses.order_by("sale__date", "pk"):
        items = payment.sale.items.filter(
            kind=SaleItemKind.SERVICE, package_payment=None
        ).select_related("staff_member")
        events.append(
            _event(
                payment.sale.date,
                "used",
                -payment.amount,
                services=[item.name for item in items],
                people=sorted({str(item.staff_member) for item in items if item.staff_member}),
            )
        )
    if voucher.is_voided and voucher.voided_at is not None:
        events.append(
            _event(
                timezone.localdate(voucher.voided_at, zone),
                "voided",
                None,
                reason=voucher.void_reason,
            )
        )
    return events


class VoucherQuerySerializer(serializers.Serializer[None]):
    status = serializers.ChoiceField(choices=STATUS_FILTERS, required=False, default="all")
    q = serializers.CharField(required=False, help_text="Code, buyer or recipient.")
    client = serializers.IntegerField(
        required=False, help_text="Vouchers bought by or for this client come first."
    )


class LookupQuerySerializer(serializers.Serializer[None]):
    code = serializers.CharField(help_text="Spaces and dashes are ignored.")


class SummaryQuerySerializer(serializers.Serializer[None]):
    month = serializers.DateField(required=False, help_text="Any day of the month; this month.")


class VoucherSummarySerializer(serializers.Serializer[dict[str, Any]]):
    month = serializers.DateField(help_text="The month's first day.")
    sold_count = serializers.IntegerField()
    sold_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    open_total = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Balances of active vouchers: what the salon owes its clients.",
    )
    expiring_count = serializers.IntegerField(help_text="Active ones ending in 30 days.")
    expiring_total = serializers.DecimalField(max_digits=12, decimal_places=2)


class VoucherViewSet(
    TenantScopedViewSetMixin[Voucher],
    PartialUpdateMixin[Voucher],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Voucher],
):
    """Vouchers, newest first. ``PATCH`` extends (``valid_until``) or changes the buyer and the
    recipient; never deleted, voided instead."""

    queryset = Voucher.objects.select_related("service", "buyer", "sale")
    serializer_class = VoucherSerializer
    permission_classes = [IsAuthenticated, VoucherPermission]

    def get_serializer_class(self) -> type[BaseSerializer[Voucher]]:
        if self.action == "create":
            return PaperVoucherSerializer
        if self.action == "retrieve":
            return VoucherDetailSerializer
        return VoucherSerializer

    def get_queryset(self) -> Any:
        vouchers = super().get_queryset()
        if self.action != "list":
            return vouchers
        query = VoucherQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        values = query.validated_data
        if values["status"] != "all":
            today = tenant_today(current_membership(self.request).tenant)
            vouchers = with_status(vouchers, values["status"], today)
        if values.get("q"):
            vouchers = search(vouchers, values["q"])
        if values.get("client"):
            client = values["client"]
            mine = Q(buyer_id=client) | Q(recipient_id=client)
            vouchers = vouchers.annotate(
                theirs=Case(When(mine, then=Value(0)), default=Value(1))
            ).order_by("theirs", "-created_at", "-pk")
        return vouchers

    @extend_schema(parameters=[VoucherQuerySerializer])
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer: BaseSerializer[Voucher]) -> None:
        membership = current_membership(self.request)
        serializer.save(tenant=membership.tenant, created_by=membership.user)

    @extend_schema(request=VoidSerializer, responses=VoucherSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Voids the voucher: it can no longer pay. Its revenue, if sold here, stays."""
        voucher = self.get_object()
        data = VoidSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if voucher.is_voided:
            raise serializers.ValidationError({"reason": _("This voucher is already voided.")})
        void_voucher(voucher, current_membership(request).user, data.validated_data["reason"])
        return Response(self.get_serializer(voucher).data)

    @extend_schema(parameters=[LookupQuerySerializer], responses=VoucherSerializer)
    @action(detail=False, methods=["get"])
    def lookup(self, request: Request) -> Response:
        """The voucher with this code, for paying at checkout."""
        query = LookupQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        code = normalise_code(query.validated_data["code"])
        voucher = self.get_queryset().filter(code=code).first()
        if voucher is None:
            raise NotFound(_("There is no voucher with this code."))
        return Response(self.get_serializer(voucher).data)

    @extend_schema(parameters=[SummaryQuerySerializer], responses=VoucherSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        """The totals at the top of Vouchery."""
        query = SummaryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        today = tenant_today(tenant)
        month = (query.validated_data.get("month") or today).replace(day=1)
        next_month = (month + dt.timedelta(days=32)).replace(day=1)
        vouchers = Voucher.objects.for_tenant(tenant)
        sold = vouchers.filter(
            sale__is_voided=False, sale__date__gte=month, sale__date__lt=next_month
        ).aggregate(count=Count("pk"), total=Sum("value"))
        active = with_status(vouchers, VoucherStatus.ACTIVE, today)
        expiring = active.filter(
            valid_until__lte=today + dt.timedelta(days=EXPIRING_DAYS)
        ).aggregate(count=Count("pk"), total=Sum("balance"))
        data = {
            "month": month,
            "sold_count": sold["count"],
            "sold_total": sold["total"] or ZERO,
            "open_total": active.aggregate(total=Sum("balance"))["total"] or ZERO,
            "expiring_count": expiring["count"],
            "expiring_total": expiring["total"] or ZERO,
        }
        return Response(VoucherSummarySerializer(data).data, status=status.HTTP_200_OK)
