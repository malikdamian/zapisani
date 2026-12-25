"""Checkout endpoints (CHK-1). Closing a visit needs ``cash_desk`` and the right to its
people's visits; voiding needs ``correct_bookings``; reading sales needs ``view_finance``, or
``cash_desk`` for today's sales."""

from decimal import Decimal
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext as _
from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.api import BookingSerializer, with_first_visit, with_sale
from bookings.models import Booking, BookingItem, BookingItemAddOn
from bookings.visits import VersionConflict
from clients.models import Client
from core.api import TenantScopedModelSerializer, TenantScopedSerializer, TenantScopedViewSetMixin
from core.models import Perm
from core.permissions import current_membership
from core.tenancy import request_membership
from finance.models import PaymentMethod
from finance.recurring import tenant_today
from services.models import AddOn, Service, ServiceVatRate
from staff.models import StaffMember

from . import bulk
from .bulk import BulkVisit
from .checkout import (
    ItemInput,
    PaymentInput,
    SaleInput,
    create_sale,
    draft,
    sales_settings,
    void_sale,
)
from .models import (
    MAX_TREATMENTS,
    Package,
    PackageOffer,
    Sale,
    SaleItem,
    SaleItemKind,
    SaleMethod,
    SalePayment,
    SalesSettings,
)
from .packages_api import PackageSerializer


class SalePermission(BasePermission):
    """Flags per action; which visits exactly is checked in ``checkout.check_may_close``."""

    NEEDED = {
        "create": Perm.CLOSE_VISITS,
        "draft": Perm.CLOSE_VISITS,
        "void": Perm.CORRECT_BOOKINGS,
        "to_close": Perm.CLOSE_VISITS,
        "bulk_close": Perm.CLOSE_VISITS,
        "bulk_no_show": Perm.CLOSE_VISITS,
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
            "booking_add_on",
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
            "package",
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
    package = serializers.IntegerField(
        source="package_use.package_id",
        read_only=True,
        allow_null=True,
        default=None,
        help_text="The karnet that covers ``sale_item`` (method package).",
    )

    class Meta:
        model = SalePayment
        fields = [
            "id",
            "method",
            "amount",
            "cash_received",
            "change",
            "voucher",
            "sale_item",
            "package",
        ]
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


class DraftAddOnSerializer(serializers.Serializer[BookingItemAddOn]):
    booking_add_on = serializers.IntegerField(source="pk")
    add_on = serializers.IntegerField(source="add_on_id")
    name = serializers.CharField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    catalog_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, source="add_on.price", help_text="The list today."
    )
    vat_rate = serializers.ChoiceField(choices=ServiceVatRate.choices, source="add_on.vat_rate")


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
    catalog_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        source="service.price",
        help_text='The price list today, for "w cenniku: X zł" next to another price.',
    )
    catalog_price_max = serializers.DecimalField(
        max_digits=10, decimal_places=2, source="service.price_max", allow_null=True
    )
    vat_rate = serializers.ChoiceField(choices=ServiceVatRate.choices, source="service.vat_rate")
    add_ons = DraftAddOnSerializer(
        many=True, source="add_ons.all", help_text="Each one is an item of its own (kind addon)."
    )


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
        max_digits=5, decimal_places=2, help_text="The client's discount on services and add-ons."
    )
    product_discount_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, help_text="The client's discount on products."
    )
    received_by = serializers.IntegerField(
        source="received_by.pk", allow_null=True, help_text="The person of the account, if any."
    )
    send_after_visit = serializers.BooleanField(
        help_text='Show "Wyślij podziękowanie": the salon sends a message after visits.'
    )
    after_visit_problem = serializers.CharField(
        help_text="Why this client will not get that message, e.g. no consent; empty when she will."
    )
    after_visit_at = serializers.DateTimeField(
        allow_null=True, help_text="When that message goes if the visit is closed now."
    )
    after_visit_at_with_care = serializers.DateTimeField(
        allow_null=True, help_text="The same when the client also gets advice after the visit."
    )
    send_care = serializers.BooleanField(
        help_text='Show "Wyślij zalecenia po zabiegu": the visit has advice for afterwards.'
    )
    care_problem = serializers.CharField(
        help_text="Why this client will not get the advice; empty when she will."
    )
    packages = PackageSerializer(
        many=True,
        help_text="Her karnety that can be used on the day of the visit or are not paid in full, "
        "the one ending first on top. The status is the one on that day.",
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
        help_text="The service of the visit this item closes, or the one ``add_on`` is added to.",
    )
    booking_add_on = serializers.PrimaryKeyRelatedField(
        queryset=BookingItemAddOn.objects.select_related("add_on"),
        required=False,
        allow_null=True,
        help_text="Kind addon: the add-on of the visit this item closes.",
    )
    add_on = serializers.PrimaryKeyRelatedField(
        queryset=AddOn.objects.all(),
        required=False,
        allow_null=True,
        help_text="Kind addon: one from the list, added to ``booking_item`` at checkout. The time "
        "of the visit stays.",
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
        help_text="Required for a price range and for products; otherwise the price list's. A "
        "karnet: the amount paid now, everything owed when empty. Ignored for a service that a "
        "karnet pays for.",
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
        help_text="A voucher or karnet sold: the usual validity from today when empty.",
    )
    recipient_name = serializers.CharField(
        max_length=200,
        required=False,
        default="",
        allow_blank=True,
        help_text="A voucher sold: the first and last name of the person it is for.",
    )
    recipient = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(),
        required=False,
        allow_null=True,
        help_text="A voucher sold for a client: her name is used when recipient_name is empty.",
    )
    package_offer = serializers.PrimaryKeyRelatedField(
        queryset=PackageOffer.objects.all(),
        required=False,
        allow_null=True,
        help_text="A new karnet: its kind.",
    )
    package = serializers.PrimaryKeyRelatedField(
        queryset=Package.objects.all(),
        required=False,
        allow_null=True,
        help_text="An instalment: the client's karnet it is for.",
    )
    treatments = serializers.IntegerField(
        min_value=1,
        max_value=MAX_TREATMENTS,
        required=False,
        allow_null=True,
        help_text="A new karnet: as many as its kind has when empty.",
    )
    package_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
        help_text="A new karnet: its whole price; the price of its kind when empty.",
    )


class SalePaymentInputSerializer(TenantScopedSerializer[None]):
    method = serializers.ChoiceField(choices=SaleMethod.choices)
    amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        help_text="Required, except for a karnet: it always pays the value of one treatment.",
    )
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
    item = serializers.IntegerField(
        min_value=0,
        required=False,
        allow_null=True,
        help_text="Method package: the index in ``items`` of the service the karnet pays for.",
    )
    package = serializers.PrimaryKeyRelatedField(
        queryset=Package.objects.all(),
        required=False,
        allow_null=True,
        help_text="Method package: the client's karnet.",
    )
    package_item = serializers.IntegerField(
        min_value=0,
        required=False,
        allow_null=True,
        help_text="Method package: instead of ``package``, the index in ``items`` of the karnet "
        "sold in this checkout.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["method"] != SaleMethod.PACKAGE and "amount" not in attrs:
            raise serializers.ValidationError({"amount": _("Enter the amount.")})
        return attrs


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
    removed_add_ons = serializers.PrimaryKeyRelatedField(
        queryset=BookingItemAddOn.objects.all(),
        many=True,
        required=False,
        default=list,
        help_text="Add-ons of the visit that were not done: they are taken off it. The others must "
        "be in ``items``.",
    )
    note = serializers.CharField(required=False, default="", allow_blank=True)
    accept_warnings = serializers.BooleanField(
        required=False, default=False, help_text="Save despite the warnings, e.g. about a voucher."
    )
    send_after_visit = serializers.BooleanField(
        required=False,
        default=True,
        help_text='"Wyślij podziękowanie": false stops the message after this visit.',
    )
    send_care = serializers.BooleanField(
        required=False,
        default=True,
        help_text='"Wyślij zalecenia po zabiegu": false stops the advice after this visit.',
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


class ToCloseQuerySerializer(TenantScopedSerializer[None]):
    staff_member = serializers.PrimaryKeyRelatedField(
        queryset=StaffMember.objects.all(), required=False
    )
    date_after = serializers.DateField(required=False, help_text="The first day of the visits.")
    date_before = serializers.DateField(required=False, help_text="The last day of the visits.")


class BulkPriceSerializer(TenantScopedSerializer[None]):
    booking_item = serializers.PrimaryKeyRelatedField(queryset=BookingItem.objects.all())
    list_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal(0))


class BulkVisitSerializer(TenantScopedSerializer[None]):
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all())
    version = serializers.IntegerField()
    method = serializers.ChoiceField(
        choices=PaymentMethod.choices,
        required=False,
        default=PaymentMethod.CARD,
        help_text="Closing only.",
    )
    prices = BulkPriceSerializer(
        many=True,
        required=False,
        default=list,
        help_text="Closing only: the final prices of services with a price range.",
    )


class BulkSerializer(serializers.Serializer[None]):
    visits = BulkVisitSerializer(many=True, allow_empty=False)


class BulkDoneSerializer(serializers.Serializer[dict[str, Any]]):
    count = serializers.IntegerField()
    with_package = serializers.ListField(
        child=serializers.IntegerField(), help_text="The visits closed with a karnet."
    )


class PlannedPackageSerializer(serializers.Serializer[Any]):
    booking_item = serializers.IntegerField()
    package = serializers.IntegerField(source="use.package.pk")
    name = serializers.CharField(source="use.package.name")
    treatments = serializers.IntegerField(source="use.package.treatments")
    number = serializers.IntegerField(source="use.number", help_text='3 in "zabieg 3 z 6".')
    left = serializers.IntegerField(source="use.left", help_text="Treatments left afterwards.")
    value = serializers.DecimalField(source="use.value", max_digits=10, decimal_places=2)


class ToCloseSerializer(BookingSerializer):
    packages = serializers.SerializerMethodField(
        help_text="Services that a karnet will pay for when the whole list is closed."
    )

    class Meta(BookingSerializer.Meta):
        fields = [*BookingSerializer.Meta.fields, "packages"]
        read_only_fields = fields

    @extend_schema_field(PlannedPackageSerializer(many=True))
    def get_packages(self, booking: Booking) -> Any:
        planned = self.context["planned_packages"]
        uses = [
            {"booking_item": item.pk, "use": planned[item.pk]}
            for item in booking.items.all()
            if item.pk in planned
        ]
        return PlannedPackageSerializer(uses, many=True).data


class BulkProblemSerializer(serializers.Serializer[Any]):
    booking = serializers.IntegerField()
    messages = serializers.ListField(child=serializers.CharField())


class BulkRefusedSerializer(serializers.Serializer[dict[str, Any]]):
    visits = BulkProblemSerializer(many=True, help_text="Nothing was saved because of these.")


def bulk_visits(values: dict[str, Any]) -> list[BulkVisit]:
    return [
        BulkVisit(
            booking=visit["booking"],
            version=visit["version"],
            method=visit["method"],
            prices={price["booking_item"].pk: price["list_price"] for price in visit["prices"]},
        )
        for visit in values["visits"]
    ]


def sale_input(values: dict[str, Any]) -> SaleInput:
    return SaleInput(
        items=[ItemInput(**item) for item in values["items"]],
        payments=[PaymentInput(**payment) for payment in values["payments"]],
        received_by=values.get("received_by"),
        booking=values.get("booking"),
        version=values.get("version"),
        client=values.get("client"),
        note=values["note"],
        removed_add_ons=values["removed_add_ons"],
        send_after_visit=values["send_after_visit"],
        send_care=values["send_care"],
    )


class SaleViewSet(
    TenantScopedViewSetMixin[Sale],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Sale],
):
    """Sales, newest first. Never edited or deleted: a wrong one is voided and saved again."""

    queryset = Sale.objects.select_related("client", "received_by").prefetch_related(
        "items__staff_member", "payments__package_use"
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
        Any price may be typed for a service (FIX-3); a range needs one. Voucher problems give
        ``warnings`` unless ``accept_warnings``. 409 with the
        current visit when it changed after ``version``."""
        data = SaleInputSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        membership = current_membership(request)
        if values.get("booking") is None and not membership.has_perm(Perm.CASH_DESK):
            raise PermissionDenied(_("A sale without a visit needs the cash desk."))
        try:
            sale = create_sale(membership, sale_input(values), values["accept_warnings"])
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
        context = {**self.get_serializer_context(), "package_day": result.day}
        return Response(DraftSerializer(result, context=context).data)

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

    @extend_schema(
        parameters=[ToCloseQuerySerializer],
        responses=ToCloseSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"], url_path="to-close", pagination_class=None)
    def to_close(self, request: Request) -> Response:
        """Do rozliczenia: past visits still scheduled or confirmed, oldest first."""
        context = self.get_serializer_context()
        query = ToCloseQuerySerializer(data=request.query_params, context=context)
        query.is_valid(raise_exception=True)
        values = query.validated_data
        bookings = bulk.to_close(
            current_membership(request),
            values.get("staff_member"),
            values.get("date_after"),
            values.get("date_before"),
        )
        bookings = with_first_visit(
            with_sale(
                bookings.select_related("client", "tenant").prefetch_related(
                    "items__service", "items__add_ons"
                )
            )
        )
        visits = list(bookings)
        context = {**context, "planned_packages": bulk.planned_packages(visits)}
        return Response(ToCloseSerializer(visits, many=True, context=context).data)

    @extend_schema(
        request=BulkSerializer, responses={200: BulkDoneSerializer, 400: BulkRefusedSerializer}
    )
    @action(detail=False, methods=["post"], url_path="bulk-close")
    def bulk_close(self, request: Request) -> Response:
        """Closes the visits at their list prices with one method each, dated on the visit's
        day; a karnet that fits pays for its services. All or nothing: 400 lists the visits that
        could not be closed."""
        return self._bulk(request, bulk.close_visits, bulk.closed_with_package)

    @extend_schema(
        request=BulkSerializer, responses={200: BulkDoneSerializer, 400: BulkRefusedSerializer}
    )
    @action(detail=False, methods=["post"], url_path="bulk-no-show")
    def bulk_no_show(self, request: Request) -> Response:
        """Marks the visits as "Nie przyszła". All or nothing, like ``bulk-close``."""
        return self._bulk(request, bulk.mark_no_shows)

    def _bulk(self, request: Request, run: Any, with_package: Any = None) -> Response:
        data = BulkSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        try:
            done = run(current_membership(request), bulk_visits(data.validated_data))
        except bulk.BulkRefused as refused:
            problems = [vars(problem) for problem in refused.problems]
            return Response(
                BulkRefusedSerializer({"visits": problems}).data,
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            BulkDoneSerializer(
                {"count": len(done), "with_package": with_package(done) if with_package else []}
            ).data
        )
