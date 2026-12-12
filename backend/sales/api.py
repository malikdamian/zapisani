"""Checkout endpoints (CHK-1). Closing a visit needs ``cash_desk`` and the right to its
people's visits; voiding needs ``correct_bookings``; reading sales needs ``view_finance``, or
``cash_desk`` for today's sales."""

from decimal import Decimal
from typing import Any

from django.db.models import QuerySet
from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.api import BookingSerializer
from bookings.models import Booking, BookingItem
from bookings.visits import VersionConflict
from clients.models import Client
from core.api import TenantScopedModelSerializer, TenantScopedSerializer, TenantScopedViewSetMixin
from core.models import Perm
from core.permissions import current_membership
from core.tenancy import request_membership
from finance.recurring import tenant_today
from services.models import Service, ServiceVatRate
from staff.models import StaffMember

from .checkout import (
    ItemInput,
    PaymentInput,
    SaleInput,
    create_sale,
    draft,
    sales_settings,
    void_sale,
)
from .models import Sale, SaleItem, SaleItemKind, SaleMethod, SalePayment, SalesSettings


class SalePermission(BasePermission):
    """Flags per action; which visits exactly is checked in ``checkout.check_may_close``."""

    NEEDED = {
        "create": Perm.CASH_DESK,
        "draft": Perm.CASH_DESK,
        "void": Perm.CORRECT_BOOKINGS,
    }

    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        if membership is None:
            return False
        name = getattr(view, "action", None) or ""
        if name == "sales_settings":
            return request.method in SAFE_METHODS or membership.has_perm(Perm.MANAGE_SETTINGS)
        if name in self.NEEDED:
            return membership.has_perm(self.NEEDED[name])
        return membership.has_perm(Perm.VIEW_FINANCE) or membership.has_perm(Perm.CASH_DESK)


# --- Output ------------------------------------------------------------------------------------


class SaleItemSerializer(TenantScopedModelSerializer[SaleItem]):
    staff_member_name = serializers.SerializerMethodField()

    class Meta:
        model = SaleItem
        fields = [
            "id",
            "position",
            "kind",
            "booking_item",
            "service",
            "name",
            "staff_member",
            "staff_member_name",
            "list_price",
            "discount",
            "price",
            "vat_rate",
            "is_free",
            "purchase_cost",
            "commission_rate",
            "commission_amount",
            "voucher",
        ]
        read_only_fields = fields
        extra_kwargs = {
            "commission_rate": {"help_text": "Null without view_all_earnings."},
            "commission_amount": {"help_text": "Null without view_all_earnings."},
        }

    def get_staff_member_name(self, item: SaleItem) -> str | None:
        return str(item.staff_member) if item.staff_member else None

    def to_representation(self, instance: SaleItem) -> dict[str, Any]:
        data: dict[str, Any] = super().to_representation(instance)
        membership = request_membership(self.context.get("request"))
        if membership is None or not membership.has_perm(Perm.VIEW_ALL_EARNINGS):
            data["commission_rate"] = data["commission_amount"] = None
        return data


class SalePaymentSerializer(TenantScopedModelSerializer[SalePayment]):
    change = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        allow_null=True,
        help_text="Cash received minus the cash to pay.",
    )

    class Meta:
        model = SalePayment
        fields = ["id", "method", "amount", "cash_received", "change", "voucher"]
        read_only_fields = fields


class SaleSerializer(TenantScopedModelSerializer[Sale]):
    client_name = serializers.SerializerMethodField()
    received_by_name = serializers.SerializerMethodField()
    items = SaleItemSerializer(many=True, read_only=True)
    payments = SalePaymentSerializer(many=True, read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "booking",
            "client",
            "client_name",
            "date",
            "performed_on",
            "received_by",
            "received_by_name",
            "total",
            "note",
            "is_voided",
            "void_reason",
            "voided_at",
            "items",
            "payments",
            "created_at",
        ]
        read_only_fields = fields
        extra_kwargs = {
            "date": {"help_text": "The day the money was taken (its revenue and Kasa day)."},
            "performed_on": {"help_text": "The day of the visit: commission counts in its month."},
        }

    def get_client_name(self, sale: Sale) -> str | None:
        return str(sale.client) if sale.client else None

    def get_received_by_name(self, sale: Sale) -> str | None:
        return str(sale.received_by) if sale.received_by else None


class DraftItemSerializer(serializers.Serializer[BookingItem]):
    booking_item = serializers.IntegerField(source="pk")
    service = serializers.IntegerField(source="service_id")
    name = serializers.CharField(source="service.name")
    staff_member = serializers.IntegerField(source="staff_member_id")
    staff_member_name = serializers.CharField(source="staff_member")
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    price_max = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        allow_null=True,
        help_text="Set for a price range: the final price must be typed.",
    )
    vat_rate = serializers.ChoiceField(choices=ServiceVatRate.choices, source="service.vat_rate")


class DraftClientSerializer(serializers.Serializer[Client]):
    id = serializers.IntegerField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    phone = serializers.CharField()
    alert = serializers.CharField()


class DraftSerializer(serializers.Serializer[Any]):
    booking = serializers.IntegerField(source="booking.pk")
    version = serializers.IntegerField(source="booking.version")
    client = DraftClientSerializer(source="booking.client")
    items = DraftItemSerializer(many=True)
    service_discount_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, help_text="The client's discount on services."
    )
    product_discount_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, help_text="The client's discount on products."
    )
    received_by = serializers.IntegerField(
        source="received_by.pk", allow_null=True, help_text="The person of the account, if any."
    )


class SalesSettingsSerializer(TenantScopedModelSerializer[SalesSettings]):
    class Meta:
        model = SalesSettings
        fields = ["voucher_validity_months", "bulk_payment_method", "free_items_earn_commission"]


# --- Input -------------------------------------------------------------------------------------


class SaleItemInputSerializer(TenantScopedSerializer[None]):
    kind = serializers.ChoiceField(choices=SaleItemKind.choices)
    booking_item = serializers.PrimaryKeyRelatedField(
        queryset=BookingItem.objects.all(),
        required=False,
        allow_null=True,
        help_text="The service of the visit this item closes.",
    )
    service = serializers.PrimaryKeyRelatedField(
        queryset=Service.objects.all(),
        required=False,
        allow_null=True,
        help_text="For a service added at checkout.",
    )
    name = serializers.CharField(
        max_length=200, required=False, default="", help_text="The product's name."
    )
    staff_member = serializers.PrimaryKeyRelatedField(
        queryset=StaffMember.objects.all(),
        required=False,
        allow_null=True,
        help_text="Who did the service; the visit's person when not sent.",
    )
    list_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal(0),
        required=False,
        allow_null=True,
        help_text="Required for a price range and for products; otherwise the price list's.",
    )
    discount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal(0), required=False, default=Decimal(0)
    )
    is_free = serializers.BooleanField(required=False, default=False)
    purchase_cost = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal(0), required=False, allow_null=True
    )
    vat_rate = serializers.ChoiceField(
        choices=ServiceVatRate.choices,
        required=False,
        default="",
        allow_blank=True,
        help_text="For products; 23% when empty.",
    )
    voucher_code = serializers.CharField(
        max_length=30,
        required=False,
        default="",
        allow_blank=True,
        help_text="A voucher sold: a typed code (paper); a new one is made when empty.",
    )
    valid_until = serializers.DateField(
        required=False,
        allow_null=True,
        help_text="A voucher sold: the salon's validity from today when empty.",
    )
    recipient_name = serializers.CharField(
        max_length=200, required=False, default="", allow_blank=True
    )


class SalePaymentInputSerializer(serializers.Serializer[None]):
    method = serializers.ChoiceField(choices=SaleMethod.choices)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    cash_received = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal(0),
        required=False,
        allow_null=True,
        help_text="Only for cash.",
    )
    voucher_code = serializers.CharField(
        max_length=30,
        required=False,
        default="",
        allow_blank=True,
        help_text="The code of the voucher that pays (method voucher).",
    )


class SaleInputSerializer(TenantScopedSerializer[None]):
    booking = serializers.PrimaryKeyRelatedField(
        queryset=Booking.objects.all(),
        required=False,
        allow_null=True,
        help_text="The visit to close; empty for a front-desk sale.",
    )
    version = serializers.IntegerField(
        required=False, help_text="The visit's version; required with a visit."
    )
    client = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(),
        required=False,
        allow_null=True,
        help_text="For a front-desk sale; a visit's sale takes its client.",
    )
    received_by = serializers.PrimaryKeyRelatedField(
        queryset=StaffMember.objects.all(),
        required=False,
        allow_null=True,
        help_text="Who took the money (Kto przyjął).",
    )
    items = SaleItemInputSerializer(many=True)
    payments = SalePaymentInputSerializer(many=True, required=False, default=list)
    note = serializers.CharField(required=False, default="", allow_blank=True)
    accept_warnings = serializers.BooleanField(
        required=False, default=False, help_text="Save although a price is outside its range."
    )


class VoidSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(max_length=500)


class DraftQuerySerializer(TenantScopedSerializer[None]):
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all())


# django-filter has no type hints.
class SaleFilter(filters.FilterSet):  # type: ignore[misc]
    date = filters.DateFromToRangeFilter()
    booking = filters.NumberFilter()
    client = filters.NumberFilter()
    is_voided = filters.BooleanFilter()

    class Meta:
        model = Sale
        fields: list[str] = []


def sale_input(values: dict[str, Any]) -> SaleInput:
    return SaleInput(
        items=[ItemInput(**item) for item in values["items"]],
        payments=[PaymentInput(**payment) for payment in values["payments"]],
        received_by=values.get("received_by"),
        booking=values.get("booking"),
        version=values.get("version"),
        client=values.get("client"),
        note=values["note"],
    )


class SaleViewSet(
    TenantScopedViewSetMixin[Sale],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Sale],
):
    """Sales, newest first. Never edited or deleted: a wrong one is voided and saved again."""

    queryset = Sale.objects.select_related("client", "received_by").prefetch_related(
        "items__staff_member", "payments"
    )
    serializer_class = SaleSerializer
    permission_classes = [IsAuthenticated, SalePermission]
    filter_backends = [DjangoFilterBackend]
    filterset_class = SaleFilter

    def get_queryset(self) -> QuerySet[Sale]:
        sales = super().get_queryset()
        membership = current_membership(self.request)
        if self.action in ("list", "retrieve") and not membership.has_perm(Perm.VIEW_FINANCE):
            sales = sales.filter(date=tenant_today(membership.tenant))
        return sales

    @extend_schema(
        request=SaleInputSerializer,
        responses={201: SaleSerializer, 409: BookingSerializer},
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Closes a visit (completing it) or saves a front-desk sale, with its revenue entries.
        Prices outside a range give ``warnings`` unless ``accept_warnings``. 409 with the
        current visit when it changed after ``version``."""
        data = SaleInputSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        try:
            sale = create_sale(
                current_membership(request), sale_input(values), values["accept_warnings"]
            )
        except VersionConflict as conflict:
            visit = BookingSerializer(conflict.booking, context=self.get_serializer_context())
            return Response(visit.data, status=status.HTTP_409_CONFLICT)
        fresh = self.get_queryset().get(pk=sale.pk)
        return Response(self.get_serializer(fresh).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=VoidSerializer, responses=SaleSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Voids the sale: its revenue entries are archived and its visit is open again."""
        sale = self.get_object()
        data = VoidSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        void_sale(current_membership(request), sale, data.validated_data["reason"])
        return Response(self.get_serializer(self.get_queryset().get(pk=sale.pk)).data)

    @extend_schema(parameters=[DraftQuerySerializer], responses=DraftSerializer, filters=False)
    @action(detail=False, methods=["get"])
    def draft(self, request: Request) -> Response:
        """What the checkout of a visit starts with: its services and the client's discounts."""
        query = DraftQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        result = draft(current_membership(request), query.validated_data["booking"])
        return Response(DraftSerializer(result).data)

    @extend_schema(methods=["GET"], request=None, responses=SalesSettingsSerializer, filters=False)
    @extend_schema(
        methods=["PATCH"],
        request=SalesSettingsSerializer,
        responses=SalesSettingsSerializer,
        filters=False,
    )
    @action(detail=False, methods=["get", "patch"], url_path="settings")
    def sales_settings(self, request: Request) -> Response:
        """The salon's checkout settings; everyone reads them, ``manage_settings`` changes."""
        settings = sales_settings(current_membership(request).tenant)
        if request.method == "GET":
            return Response(SalesSettingsSerializer(settings).data)
        data = SalesSettingsSerializer(
            settings, data=request.data, partial=True, context=self.get_serializer_context()
        )
        data.is_valid(raise_exception=True)
        data.save()
        return Response(data.data)
