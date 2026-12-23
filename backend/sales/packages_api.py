"""Karnety (PKG-1, PKG-6): the kinds the salon sells and the karnety of its clients. Kinds are
changed with ``manage_services``. Karnety are read with ``close_visits`` or ``view_finance``, and
sold and used through ``POST /api/sales/``; ``manage_finance`` changes them here."""

import datetime as dt
from decimal import Decimal
from functools import cached_property
from typing import Any

from django.db.models import DecimalField, F, Prefetch, QuerySet, Sum
from django.db.models.functions import Greatest
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView

from clients.models import Client
from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import current_membership
from core.tenancy import request_membership
from finance.models import Expense, PaymentMethod
from finance.recurring import tenant_today
from services.models import Service, ServiceVatRate

from .models import (
    MAX_TREATMENTS,
    Package,
    PackageOffer,
    PackageStatus,
    PackageUse,
    PackageUseKind,
    SaleItem,
    SaleMethod,
)
from .package_changes import (
    EarlierPackage,
    add_earlier_package,
    correct_package,
    end_package,
    extend_package,
)
from .packages import (
    CENT,
    MONEY,
    ZERO,
    PackageState,
    active,
    ending,
    finished,
    fitting,
    owing,
    package_state,
    search,
    treatments_value,
    vat_rates,
    with_booked,
    with_counts,
)

PACKAGE_FILTERS = [
    ("active", "Active"),
    ("ending", "Active, ending in 30 days"),
    ("owed", "Not paid in full"),
    ("finished", "Used, expired or ended"),
    ("all", "All"),
]


class OfferPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        if membership is None:
            return False
        return membership.has_perm(Perm.MANAGE_SERVICES) or (
            request.method in SAFE_METHODS and membership.has_perm(Perm.CLOSE_VISITS)
        )


class PackagePermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        if membership is None:
            return False
        if request.method not in SAFE_METHODS:
            return membership.has_perm(Perm.MANAGE_FINANCE)
        if membership.has_perm(Perm.VIEW_FINANCE):
            return True
        # Sums are finance data.
        return getattr(view, "action", None) != "summary" and membership.has_perm(Perm.CLOSE_VISITS)


# --- Kinds ---------------------------------------------------------------------------------------


class PackageOfferSerializer(TenantScopedModelSerializer[PackageOffer]):
    services = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Service.objects.all(),
        allow_empty=False,
        help_text="At least one; all with the same VAT rate. Saving sends the full list.",
    )
    service_names = serializers.SerializerMethodField()
    vat_rate = serializers.SerializerMethodField(help_text="The rate its services have today.")
    treatment_price = serializers.SerializerMethodField(help_text="The price of one treatment.")

    class Meta:
        model = PackageOffer
        fields = [
            "id",
            "name",
            "services",
            "service_names",
            "treatments",
            "price",
            "treatment_price",
            "vat_rate",
            "validity_months",
            "is_archived",
        ]
        extra_kwargs = {"validity_months": {"help_text": "18 when not sent."}}

    def get_service_names(self, offer: PackageOffer) -> list[str]:
        return [service.name for service in offer.services.all()]

    @extend_schema_field(serializers.ChoiceField(choices=ServiceVatRate.choices, allow_null=True))
    def get_vat_rate(self, offer: PackageOffer) -> str | None:
        return next(iter(vat_rates(offer.services.all())), None)

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2))
    def get_treatment_price(self, offer: PackageOffer) -> str:
        return f"{treatments_value(offer.price, offer.treatments):.2f}"

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        offer = self.instance
        archived = attrs.get("is_archived", offer.is_archived if offer else False)
        if archived:
            return attrs
        kept = set(offer.services.all()) if offer else set()
        services = set(attrs["services"]) if "services" in attrs else kept
        gone = sorted(service.name for service in services - kept if service.is_archived)
        if gone:
            raise serializers.ValidationError(
                {"services": _("%(name)s is archived.") % {"name": ", ".join(gone)}}
            )
        price = attrs.get("price", offer.price if offer else ZERO)
        treatments = attrs.get("treatments", offer.treatments if offer else 1)
        # Every treatment must be worth something: it is a payment.
        if price < treatments * CENT:
            raise serializers.ValidationError({"price": _("Enter the price.")})
        if len(vat_rates(services)) > 1:
            raise serializers.ValidationError(
                {"services": _("All services of a karnet need the same VAT rate.")}
            )
        name = attrs.get("name", offer.name if offer else "")
        tenant = current_membership(self.context["request"]).tenant
        same_name = PackageOffer.objects.for_tenant(tenant).filter(
            is_archived=False, name__iexact=name
        )
        if offer is not None:
            same_name = same_name.exclude(pk=offer.pk)
        if same_name.exists():
            raise serializers.ValidationError(
                {"name": _("A kind of karnet with this name already exists.")}
            )
        return attrs


class PackageOfferViewSet(
    TenantScopedViewSetMixin[PackageOffer],
    HistoryViewSetMixin[PackageOffer],
    PartialUpdateMixin[PackageOffer],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[PackageOffer],
):
    """The "Karnety" tab of Usługi: the kinds of karnety, archived ones too. A change does not
    touch karnety already sold."""

    queryset = PackageOffer.objects.prefetch_related("services")
    serializer_class = PackageOfferSerializer
    permission_classes = [IsAuthenticated, OfferPermission]


# --- Karnety -------------------------------------------------------------------------------------


class PackageSerializer(TenantScopedModelSerializer[Package]):
    client_name = serializers.CharField(source="client.__str__", read_only=True)
    service_names = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    used = serializers.SerializerMethodField()
    left = serializers.SerializerMethodField(help_text="Treatments left.")
    next_value = serializers.SerializerMethodField(
        help_text="What the next treatment is worth; empty when none is left."
    )
    value_left = serializers.SerializerMethodField(
        help_text="What all treatments left are worth together."
    )
    paid = serializers.SerializerMethodField()
    owed = serializers.SerializerMethodField(help_text="What is still to pay.")

    class Meta:
        model = Package
        fields = [
            "id",
            "client",
            "client_name",
            "offer",
            "name",
            "services",
            "service_names",
            "treatments",
            "used",
            "left",
            "price",
            "next_value",
            "value_left",
            "paid",
            "owed",
            "vat_rate",
            "valid_until",
            "status",
            "note",
            "ended_at",
            "end_reason",
            "created_at",
        ]
        read_only_fields = fields

    @cached_property
    def today(self) -> dt.date:
        """Or the day of the visit in its checkout (``package_day``)."""
        day: dt.date | None = self.context.get("package_day")
        return day or tenant_today(current_membership(self.context["request"]).tenant)

    def state(self, package: Package) -> PackageState:
        return package_state(package, self.today)

    def get_service_names(self, package: Package) -> list[str]:
        return [service.name for service in package.services.all()]

    @extend_schema_field(serializers.ChoiceField(choices=PackageStatus.choices))
    def get_status(self, package: Package) -> str:
        return self.state(package).status

    def get_used(self, package: Package) -> int:
        return self.state(package).used

    def get_left(self, package: Package) -> int:
        return self.state(package).left

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_next_value(self, package: Package) -> str | None:
        value = self.state(package).next_value
        return None if value is None else f"{value:.2f}"

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2))
    def get_value_left(self, package: Package) -> str:
        return f"{package.price - self.state(package).used_value:.2f}"

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2))
    def get_paid(self, package: Package) -> str:
        return f"{self.state(package).paid:.2f}"

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2))
    def get_owed(self, package: Package) -> str:
        return f"{self.state(package).owed:.2f}"


class FittingPackageSerializer(PackageSerializer):
    booked = serializers.IntegerField(
        source="booked_count",
        read_only=True,
        help_text="Services this karnet includes in all open visits of the client, past ones too.",
    )

    class Meta(PackageSerializer.Meta):
        fields = [*PackageSerializer.Meta.fields, "booked"]
        read_only_fields = fields


class PackageUseSerializer(TenantScopedModelSerializer[PackageUse]):
    kind = serializers.ChoiceField(choices=PackageUseKind.choices, read_only=True)
    service_name = serializers.SerializerMethodField()
    staff_member_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField(
        help_text="Who entered it: marked the no-show or corrected the number."
    )
    number = serializers.SerializerMethodField(
        help_text='How many treatments were used after this one: 3 in "zabieg 3 z 6".'
    )

    class Meta:
        model = PackageUse
        fields = [
            "id",
            "kind",
            "count",
            "number",
            "value",
            "date",
            "booking_item",
            "service_name",
            "staff_member",
            "staff_member_name",
            "created_by_name",
            "note",
        ]
        read_only_fields = fields

    def get_service_name(self, use: PackageUse) -> str | None:
        return use.booking_item.service.name if use.booking_item else None

    def get_staff_member_name(self, use: PackageUse) -> str | None:
        return str(use.staff_member) if use.staff_member else None

    def get_created_by_name(self, use: PackageUse) -> str | None:
        user = use.created_by
        return (user.get_full_name() or user.email) if user else None

    def get_number(self, use: PackageUse) -> int:
        number: int = getattr(use, "number", 0)
        return number


class PackagePaymentSerializer(serializers.Serializer[Any]):
    sale = serializers.IntegerField(source="sale_id")
    date = serializers.DateField(source="sale.date")
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, source="price")
    is_sale = serializers.SerializerMethodField(
        help_text="The sale of the karnet; the others are instalments."
    )
    methods = serializers.SerializerMethodField()
    received_by_name = serializers.SerializerMethodField()

    def get_is_sale(self, item: Any) -> bool:
        return bool(item.sale_id == item.package.sale_id)

    @extend_schema_field(
        serializers.ListField(child=serializers.ChoiceField(choices=SaleMethod.choices))
    )
    def get_methods(self, item: SaleItem) -> list[str]:
        return [payment.method for payment in item.sale.payments.all()]

    def get_received_by_name(self, item: SaleItem) -> str | None:
        return str(item.sale.received_by) if item.sale.received_by else None


class PackageRefundSerializer(serializers.Serializer[Expense]):
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, source="gross_amount")
    method = serializers.ChoiceField(choices=PaymentMethod.choices, source="payment_method")


class PackageDetailSerializer(PackageSerializer):
    suggested_refund = serializers.SerializerMethodField(
        help_text="What was paid minus the value of the treatments used, never below 0."
    )
    refund = serializers.SerializerMethodField(help_text="Money given back when it was ended.")
    uses = serializers.SerializerMethodField(help_text="Oldest first, without cancelled ones.")
    payments = serializers.SerializerMethodField(help_text="Oldest first, of active sales.")

    class Meta(PackageSerializer.Meta):
        fields = [
            *PackageSerializer.Meta.fields,
            "paid_before",
            "suggested_refund",
            "refund",
            "uses",
            "payments",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2))
    def get_suggested_refund(self, package: Package) -> str:
        state = self.state(package)
        return f"{max(ZERO, state.paid - state.used_value):.2f}"

    @extend_schema_field(PackageRefundSerializer(allow_null=True))
    def get_refund(self, package: Package) -> Any:
        refund = package.refund
        # Finance can take the expense back.
        if refund is None or refund.is_archived:
            return None
        return PackageRefundSerializer(refund).data

    @extend_schema_field(PackageUseSerializer(many=True))
    def get_uses(self, package: Package) -> Any:
        uses = [use for use in package.uses.all() if not use.is_cancelled]
        used = 0
        for use in uses:
            used += use.count
            use.number = used  # type: ignore[attr-defined]
        return PackageUseSerializer(uses, many=True, context=self.context).data

    @extend_schema_field(PackagePaymentSerializer(many=True))
    def get_payments(self, package: Package) -> Any:
        items = (
            package.sale_items.filter(sale__is_voided=False)
            .select_related("package", "sale__received_by")
            .prefetch_related("sale__payments")
            .order_by("sale__date", "pk")
        )
        return PackagePaymentSerializer(items, many=True).data


class ExtendPackageSerializer(serializers.Serializer[None]):
    valid_until = serializers.DateField(help_text="Today or later; an expired karnet works again.")


class CorrectPackageSerializer(serializers.Serializer[None]):
    left = serializers.IntegerField(
        min_value=0, help_text="How many treatments should be left, at most the number bought."
    )
    note = serializers.CharField(max_length=500, help_text="Why; shown in the karnet's history.")


class EndPackageSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(max_length=500)
    refund = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=ZERO,
        help_text="What the client gets back, at most what was paid; 0 makes no expense.",
    )
    method = serializers.ChoiceField(
        choices=[(PaymentMethod.CASH, "Cash"), (PaymentMethod.TRANSFER, "Bank transfer")],
        default=PaymentMethod.CASH,
        help_text="Cash comes from the cash box.",
    )


class EarlierPackageSerializer(TenantScopedSerializer[None]):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())
    offer = serializers.PrimaryKeyRelatedField(
        queryset=PackageOffer.objects.prefetch_related("services"),
        required=False,
        allow_null=True,
        help_text="The kind it is; without one send a name and services.",
    )
    name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    services = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Service.objects.all(), required=False, help_text="Without a kind."
    )
    treatments = serializers.IntegerField(min_value=1, max_value=MAX_TREATMENTS)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=CENT)
    used = serializers.IntegerField(min_value=0, help_text="Treatments already done.")
    owed = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=ZERO, help_text="What is still to pay."
    )
    valid_until = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class PackageQuerySerializer(serializers.Serializer[None]):
    status = serializers.ChoiceField(choices=PACKAGE_FILTERS, required=False, default="all")
    q = serializers.CharField(required=False, help_text="The client or the karnet's name.")
    client = serializers.IntegerField(required=False, help_text="Only this client's karnety.")


class FittingQuerySerializer(TenantScopedSerializer[None]):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())
    service = serializers.PrimaryKeyRelatedField(
        queryset=Service.objects.all(),
        required=False,
        help_text="Only karnety with this service.",
    )
    date = serializers.DateField(required=False, help_text="The day of the visit; today if empty.")


class PackageSummarySerializer(serializers.Serializer[dict[str, Any]]):
    active_count = serializers.IntegerField()
    open_total = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Paid for treatments not done yet: what the salon owes its clients.",
    )
    owed_total = serializers.DecimalField(
        max_digits=12, decimal_places=2, help_text="What clients still have to pay."
    )


class PackageViewSet(
    TenantScopedViewSetMixin[Package],
    HistoryViewSetMixin[Package],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Package],
):
    """Karnety of the clients, newest first. ``POST`` enters one sold before the switch-over."""

    queryset = Package.objects.select_related("client").prefetch_related("services")
    serializer_class = PackageSerializer
    permission_classes = [IsAuthenticated, PackagePermission]

    def get_serializer_class(self) -> type[BaseSerializer[Package]]:
        return PackageSerializer if self.action == "list" else PackageDetailSerializer

    def today(self) -> dt.date:
        return tenant_today(current_membership(self.request).tenant)

    def get_queryset(self) -> QuerySet[Package]:
        packages = with_counts(super().get_queryset())
        if self.action not in ("list", "summary", "history"):
            uses = PackageUse.objects.select_related(
                "booking_item__service", "staff_member", "created_by"
            )
            return packages.select_related("client", "refund").prefetch_related(
                Prefetch("uses", queryset=uses)
            )
        if self.action != "list":
            return packages
        query = PackageQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        values = query.validated_data
        if values["status"] == "active":
            packages = active(packages, self.today())
        elif values["status"] == "ending":
            packages = ending(packages, self.today()).order_by("valid_until", "pk")
        elif values["status"] == "owed":
            packages = owing(packages)
        elif values["status"] == "finished":
            packages = finished(packages, self.today())
        if "client" in values:
            packages = packages.filter(client=values["client"])
        return search(packages, values.get("q", ""))

    @extend_schema(parameters=[PackageQuerySerializer])
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    def _details(self, package: Package, code: int = status.HTTP_200_OK) -> Response:
        fresh = self.get_queryset().get(pk=package.pk)
        return Response(self.get_serializer(fresh).data, status=code)

    @extend_schema(request=EarlierPackageSerializer, responses={201: PackageDetailSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """A karnet sold before the switch-over: no sale and no revenue."""
        data = EarlierPackageSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        package = add_earlier_package(
            current_membership(request), EarlierPackage(**data.validated_data)
        )
        return self._details(package, status.HTTP_201_CREATED)

    @extend_schema(request=ExtendPackageSerializer, responses=PackageDetailSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The "Przedłuż" button: a new end date."""
        package = self.get_object()
        data = ExtendPackageSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        extend_package(package, data.validated_data["valid_until"])
        return self._details(package)

    @extend_schema(request=CorrectPackageSerializer, responses=PackageDetailSerializer)
    @action(detail=True, methods=["post"])
    def correct(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The "Popraw liczbę" button: adds or takes off treatments."""
        package = self.get_object()
        data = CorrectPackageSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        correct_package(current_membership(request), package, **data.validated_data)
        return self._details(package)

    @extend_schema(request=EndPackageSerializer, responses=PackageDetailSerializer)
    @action(detail=True, methods=["post"])
    def end(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The "Zakończ" button: nothing is left, and a refund is an expense of today."""
        package = self.get_object()
        data = EndPackageSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        end_package(current_membership(request), package, **data.validated_data)
        return self._details(package)

    @extend_schema(
        parameters=[FittingQuerySerializer],
        responses=FittingPackageSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"])
    def fitting(self, request: Request) -> Response:
        """The client's karnety that can be used that day, the one ending first on top."""
        query = FittingQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        values = query.validated_data
        day = values.get("date") or self.today()
        packages = with_booked(fitting(values["client"], day, values.get("service")))
        rows = packages.select_related("client").prefetch_related("services")
        context = {**self.get_serializer_context(), "package_day": day}
        return Response(FittingPackageSerializer(rows, many=True, context=context).data)

    @extend_schema(responses=PackageSummarySerializer, filters=False)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        """The sums above the list."""
        packages = self.get_queryset().order_by()
        running = active(packages, self.today())
        unused = Greatest(F("paid_total") - F("used_value"), ZERO, output_field=MONEY)
        total = DecimalField(max_digits=12, decimal_places=2)
        data = {
            "active_count": running.count(),
            "open_total": running.aggregate(sum=Sum(unused, output_field=total))["sum"],
            "owed_total": owing(packages).aggregate(
                sum=Sum(F("price") - F("paid_total"), output_field=total)
            )["sum"],
        }
        return Response(
            PackageSummarySerializer(
                {name: Decimal(0) if value is None else value for name, value in data.items()}
            ).data
        )
