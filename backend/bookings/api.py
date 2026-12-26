import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import (
    BooleanField,
    Exists,
    ExpressionWrapper,
    F,
    Manager,
    Min,
    OuterRef,
    Prefetch,
    Q,
    QuerySet,
    Subquery,
)
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Client
from clients.text import search
from core.api import (
    HistoryEntrySerializer,
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.history import (
    Change,
    HistoryAction,
    HistoryEntry,
    entries_from_rows,
    history_entries,
)
from core.models import Membership, Perm
from core.permissions import (
    current_membership,
    finds_clients,
    reads_clients,
    sees_everyone,
    sees_visit_details,
)
from core.tenancy import request_membership
from messaging.care_visits import advice_to_tell
from messaging.models import CareMoment
from sales.models import (
    Package,
    PackageUse,
    PackageUseKind,
    Sale,
    SaleItem,
    SaleMethod,
    SalePayment,
)
from sales.packages import package_state, with_counts
from scheduling.blocks import Occurrence
from scheduling.models import TimeOffKind
from services.models import AddOn, Resource, Service
from staff.models import StaffMember
from treatments.visit_states import (
    VisitFormState,
    needs_guardian,
    visit_state,
    visit_states,
    with_changed_forms,
)

from .add_ons import AddOnRequest
from .clients import (
    LastService,
    VisitSummary,
    last_services,
    next_visits,
    previous_treatments,
    summary,
)
from .free_times import free_slots
from .models import (
    Booking,
    BookingItem,
    BookingItemAddOn,
    BookingStatus,
    BookingWarning,
    CancelReason,
    WaitlistEntry,
)
from .month import MonthDay, PersonDay, month_days
from .online import mark_seen, online_news
from .returns import Return, suggested_return
from .rules import DURATION_STEP, MAX_DURATION, ItemRequest, plan_visit
from .visits import (
    VersionConflict,
    VisitChanges,
    VisitData,
    change_price,
    change_status,
    create_visit,
    update_visit,
    visible_visits,
)

# The longest range the calendar asks for at once: the six weeks of a month grid.
MAX_RANGE_DAYS = 42
# History rows saved this close together by one person are one change of the visit.
SAME_CHANGE = dt.timedelta(seconds=2)
QUICK_SEARCH_LIMIT = 8


class CanBook(BasePermission):
    """Everyone sees the calendar, at least with their own visits (``visits.visible_visits``);
    the actions in ``READING`` need more. Booking needs ``manage_own_bookings`` or
    ``manage_all_bookings`` (which visits exactly is checked in ``visits.check_may_change``)."""

    READING: dict[str, Callable[[Membership], bool]] = {
        "summary": reads_clients,
        "quick_search": finds_clients,
        "last_services": finds_clients,
        "history": sees_visit_details,
        "list": sees_visit_details,
        "previous_treatments": sees_visit_details,
        "online_news": sees_everyone,
        "online_news_seen": sees_everyone,
    }

    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        if membership is None:
            return False
        name = getattr(view, "action", None) or ""
        if name in self.READING:
            return self.READING[name](membership)
        if request.method in SAFE_METHODS and name != "free_slots":
            return True
        return membership.has_perm(Perm.MANAGE_OWN_BOOKINGS) or membership.has_perm(
            Perm.MANAGE_ALL_BOOKINGS
        )


# --- Output ------------------------------------------------------------------------------------


class BookingClientSerializer(serializers.ModelSerializer[Client]):
    """What a calendar tile shows about the client."""

    class Meta:
        model = Client
        fields = ["id", "first_name", "last_name", "phone", "alert", "data_removed_at"]
        read_only_fields = ["data_removed_at"]


class BookingItemAddOnSerializer(TenantScopedModelSerializer[BookingItemAddOn]):
    class Meta:
        model = BookingItemAddOn
        fields = ["id", "add_on", "name", "price", "extra_minutes"]
        read_only_fields = fields
        extra_kwargs = {
            "price": {"allow_null": True, "help_text": "Null for whoever only does it."},
            "extra_minutes": {
                "help_text": "Already in the time of the service; 0 when it did not get longer."
            },
        }


class BookingItemSerializer(TenantScopedModelSerializer[BookingItem]):
    service_name = serializers.CharField(
        source="service.name",
        read_only=True,
        help_text="For the calendar of people who cannot read the price list.",
    )
    add_ons = BookingItemAddOnSerializer(many=True, read_only=True)

    class Meta:
        model = BookingItem
        fields = [
            "id",
            "position",
            "service",
            "service_name",
            "staff_member",
            "resource",
            "starts_at",
            "ends_at",
            "duration_minutes",
            "price",
            "price_max",
            "add_ons",
        ]
        read_only_fields = fields
        extra_kwargs = {
            "price": {
                "allow_null": True,
                "help_text": "Of the service alone. Null for whoever only does it.",
            }
        }


class BookingPackageSerializer(serializers.Serializer[Any]):
    name = serializers.CharField()
    treatments = serializers.IntegerField()
    left = serializers.IntegerField(help_text="Treatments left now.")


def describe_package(use: PackageUse) -> dict[str, Any]:
    package = use.package
    left = package_state(package, dt.date.min).left
    return {"name": package.name, "treatments": package.treatments, "left": left}


class BookingSalePaymentSerializer(serializers.Serializer[SalePayment]):
    method = serializers.ChoiceField(choices=SaleMethod.choices)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    cash_received = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        allow_null=True,
        help_text='What the client handed over in cash, for "otrzymano X · reszta Y".',
    )
    change = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    package = serializers.SerializerMethodField(help_text="The karnet that paid.")

    @extend_schema_field(BookingPackageSerializer(allow_null=True))
    def get_package(self, payment: SalePayment) -> Any:
        return None if payment.package_use is None else describe_package(payment.package_use)


class BookingSaleItemSerializer(serializers.Serializer[SaleItem]):
    booking_item = serializers.IntegerField(source="booking_item_id")
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, help_text="What the client paid, after discounts."
    )


class BookingSaleAddOnSerializer(serializers.Serializer[SaleItem]):
    booking_add_on = serializers.IntegerField(source="booking_add_on_id")
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, help_text="What the client paid, after discounts."
    )


class BookingSaleSerializer(serializers.Serializer[Sale]):
    """What the visit panel shows about the visit's checkout."""

    id = serializers.IntegerField()
    date = serializers.DateField()
    total = serializers.DecimalField(max_digits=10, decimal_places=2)
    received_by_name = serializers.CharField(source="received_by", allow_null=True)
    payments = serializers.SerializerMethodField(
        help_text="Without karnety for whoever has no close_visits."
    )
    items = serializers.SerializerMethodField(
        help_text="The visit's services with the prices charged; without what was added."
    )
    add_ons = serializers.SerializerMethodField(help_text="The same for the add-ons.")

    @extend_schema_field(BookingSalePaymentSerializer(many=True))
    def get_payments(self, sale: Sale) -> Any:
        payments: Any = sale.payments.all()
        membership = request_membership(self.context.get("request"))
        if membership is not None and not membership.has_perm(Perm.CLOSE_VISITS):
            payments = [payment for payment in payments if payment.method != SaleMethod.PACKAGE]
        return BookingSalePaymentSerializer(payments, many=True).data

    @extend_schema_field(BookingSaleItemSerializer(many=True))
    def get_items(self, sale: Sale) -> Any:
        items: Any = [item for item in sale.items.all() if item.booking_item_id is not None]
        return BookingSaleItemSerializer(items, many=True).data

    @extend_schema_field(BookingSaleAddOnSerializer(many=True))
    def get_add_ons(self, sale: Sale) -> Any:
        items: Any = [item for item in sale.items.all() if item.booking_add_on_id is not None]
        return BookingSaleAddOnSerializer(items, many=True).data


def with_payments(sales: QuerySet[Sale]) -> QuerySet[Sale]:
    """Loads what ``BookingSaleSerializer`` shows, with the counted karnety."""
    packages = with_counts(Package.objects.all())
    return sales.select_related("received_by").prefetch_related(
        "items",
        "payments__package_use",
        Prefetch("payments__package_use__package", queryset=packages),
    )


def no_show_uses() -> QuerySet[PackageUse]:
    return PackageUse.objects.filter(
        kind=PackageUseKind.NO_SHOW, is_cancelled=False
    ).prefetch_related(Prefetch("package", queryset=with_counts(Package.objects.all())))


def with_sale[Q: QuerySet[Booking]](bookings: Q) -> Q:
    """Loads each visit's sale that is not voided and the karnety its no-show used, for
    ``BookingSerializer``. Call it after the visit's items are prefetched."""
    active = with_payments(Sale.objects.filter(is_voided=False))
    return bookings.prefetch_related(
        Prefetch("sales", queryset=active, to_attr="active_sales"),
        Prefetch("items__package_uses", queryset=no_show_uses(), to_attr="no_show_uses"),
    )


def with_first_visit[B: QuerySet[Booking]](bookings: B) -> B:
    """Marks the client's first visit (UX-3): no earlier active one in Zapisani and none
    imported from Beautymanago. A cancelled visit or a no-show does not count as a visit."""
    start = BookingItem.objects.filter(booking=OuterRef("pk")).order_by("starts_at")
    earlier = BookingItem.objects.filter(
        booking__client=OuterRef("client"), is_active=True, starts_at__lt=OuterRef("own_start")
    ).exclude(booking=OuterRef("pk"))
    return bookings.annotate(own_start=Subquery(start.values("starts_at")[:1])).annotate(
        first_visit=ExpressionWrapper(
            Q(client__legacy_last_visit_at__isnull=True) & ~Exists(earlier),
            output_field=BooleanField(),
        )
    )


class SuggestedReturnSerializer(serializers.Serializer[Return]):
    weeks = serializers.IntegerField()
    day = serializers.DateField()


class BookingListSerializer(serializers.ListSerializer[Any]):
    """Works out the states of the forms for all visits at once."""

    def to_representation(self, data: Any) -> list[Any]:
        bookings = list(data.all() if isinstance(data, Manager) else data)
        self.child.form_states = visit_states(bookings)  # type: ignore[union-attr]
        return super().to_representation(bookings)


class BookingSerializer(TenantScopedModelSerializer[Booking]):
    client_info = BookingClientSerializer(source="client", read_only=True)
    items = BookingItemSerializer(many=True, read_only=True)
    overridden_rules = serializers.ListField(
        child=serializers.ChoiceField(choices=BookingWarning.choices),
        source="overridden_rule_codes",
        read_only=True,
        help_text="Warnings the visit was saved despite.",
    )
    sale = serializers.SerializerMethodField(help_text="The checkout of a closed visit.")
    first_visit = serializers.SerializerMethodField(help_text="The client's first visit here.")
    no_show_packages = serializers.SerializerMethodField(
        help_text="The karnety a no-show took a treatment from, one entry for each treatment. "
        "Empty for whoever has no close_visits."
    )
    suggested_return = serializers.SerializerMethodField(
        help_text="The day of the visit plus the shortest return interval of its services. "
        "Null when no service has one or the visit did not take place."
    )
    form_state = serializers.SerializerMethodField(
        help_text="The consent forms of the visit, for whoever sees it. Null when it needs none."
    )

    form_states: dict[int, VisitFormState | None] | None = None

    class Meta:
        model = Booking
        fields = [
            "id",
            "client",
            "client_info",
            "status",
            "cancel_reason",
            "cancel_note",
            "status_changed_at",
            "status_changed_by",
            "note",
            "source",
            "is_online_news",
            "created_by",
            "created_at",
            "updated_at",
            "version",
            "overridden_rules",
            "items",
            "sale",
            "first_visit",
            "no_show_packages",
            "suggested_return",
            "form_state",
        ]
        read_only_fields = fields
        list_serializer_class = BookingListSerializer

    def to_representation(self, instance: Booking) -> dict[str, Any]:
        """Without the right to details: only the hour, the client's name and alert, and the
        person's own services (UXR-8). The status stays, so nobody prepares for a cancelled
        visit."""
        data: dict[str, Any] = super().to_representation(instance)
        membership = request_membership(self.context.get("request"))
        if membership is not None and sees_visit_details(membership):
            return data
        own = getattr(membership, "staff_member", None)
        data["client_info"]["phone"] = ""
        data["items"] = [
            item
            | {
                "resource": None,
                "price": None,
                "price_max": None,
                "add_ons": [add_on | {"price": None} for add_on in item["add_ons"]],
            }
            for item in data["items"]
            if own is not None and item["staff_member"] == own.pk
        ]
        return data | {
            "sale": None,
            "note": "",
            "cancel_reason": "",
            "cancel_note": "",
            "is_online_news": False,
            "status_changed_by": None,
            "created_by": None,
            "overridden_rules": [],
            "first_visit": False,
            "no_show_packages": [],
            "suggested_return": None,
        }

    @extend_schema_field(serializers.ChoiceField(choices=VisitFormState.choices, allow_null=True))
    def get_form_state(self, booking: Booking) -> str | None:
        if self.form_states is None:
            return visit_state(booking)
        return self.form_states[booking.pk]

    def get_first_visit(self, booking: Booking) -> bool:
        marked: bool | None = getattr(booking, "first_visit", None)
        if marked is None:
            found = with_first_visit(Booking.objects.filter(pk=booking.pk)).get()
            marked = getattr(found, "first_visit", False)
        return bool(marked)

    @extend_schema_field(BookingPackageSerializer(many=True))
    def get_no_show_packages(self, booking: Booking) -> Any:
        membership = request_membership(self.context.get("request"))
        if booking.status != BookingStatus.NO_SHOW or (
            membership is not None and not membership.has_perm(Perm.CLOSE_VISITS)
        ):
            return []
        uses: list[PackageUse] = []
        for item in booking.items.all():
            loaded: list[PackageUse] | None = getattr(item, "no_show_uses", None)
            uses += no_show_uses().filter(booking_item=item) if loaded is None else loaded
        return BookingPackageSerializer([describe_package(use) for use in uses], many=True).data

    @extend_schema_field(SuggestedReturnSerializer(allow_null=True))
    def get_suggested_return(self, booking: Booking) -> Any:
        found = suggested_return(booking)
        return None if found is None else SuggestedReturnSerializer(found).data

    @extend_schema_field(BookingSaleSerializer(allow_null=True))
    def get_sale(self, booking: Booking) -> dict[str, Any] | None:
        sales: list[Sale] | None = getattr(booking, "active_sales", None)
        if sales is None:
            sales = list(with_payments(booking.sales.filter(is_voided=False)))
        return BookingSaleSerializer(sales[0], context=self.context).data if sales else None


class PlannedItemSerializer(serializers.Serializer[None]):
    item = serializers.IntegerField(help_text="Index of the service in the request.")
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField()
    resource = serializers.IntegerField(allow_null=True, help_text="The chosen station unit.")


class WarningSerializer(serializers.Serializer[None]):
    code = serializers.ChoiceField(choices=BookingWarning.choices)
    message = serializers.CharField()
    item = serializers.IntegerField(help_text="Index of the service in the request.")


class ConflictSerializer(serializers.Serializer[None]):
    message = serializers.CharField()
    item = serializers.IntegerField(help_text="Index of the service in the request.")


class AdviceToTellSerializer(serializers.Serializer[Any]):
    care_message = serializers.IntegerField(source="message.pk")
    moment = serializers.ChoiceField(choices=CareMoment.choices, source="message.moment")
    days = serializers.IntegerField(allow_null=True, source="message.days")
    text = serializers.CharField()
    problem = serializers.CharField(help_text="Why no message brings it.")


class PlanSerializer(serializers.Serializer[dict[str, Any]]):
    items = PlannedItemSerializer(
        many=True,
        help_text="The services that could be planned; one with a wrong length is left out.",
    )
    conflicts = serializers.ListField(
        child=serializers.CharField(), help_text="Rules 1-2: the visit cannot be saved."
    )
    item_conflicts = ConflictSerializer(
        many=True, help_text="The conflicts with the service each one belongs to."
    )
    warnings = WarningSerializer(
        many=True, help_text="Rules 3-4: saving needs accept_warnings and override_booking_rules."
    )
    needs_guardian = serializers.BooleanField(
        help_text="The client is under 18 on that day and a service has a form to sign, so a "
        "parent has to come too. A reminder that never blocks saving."
    )
    advice = AdviceToTellSerializer(
        many=True,
        help_text="Advice before the visit that no message will bring, for staff to tell the "
        "client now.",
    )


class FreeSlotSerializer(serializers.Serializer[dict[str, Any]]):
    starts_at = serializers.DateTimeField()


# --- Input -------------------------------------------------------------------------------------


class AddOnInputSerializer(TenantScopedSerializer[None]):
    add_on = serializers.PrimaryKeyRelatedField(queryset=AddOn.objects.all())
    without_time = serializers.BooleanField(
        required=False,
        allow_null=True,
        default=None,
        help_text="True: the price is added and the service does not get longer. False: with its "
        "minutes. Empty: as the visit has it, or with its minutes when it is new.",
    )
    price = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal(0),
        required=False,
        allow_null=True,
        help_text="A price for this visit. Empty: the list's, or in a change the visit's own.",
    )


class ItemInputSerializer(TenantScopedSerializer[None]):
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.all())
    staff_member = serializers.PrimaryKeyRelatedField(queryset=StaffMember.objects.all())
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=DURATION_STEP,
        max_value=MAX_DURATION,
        help_text="With the add-ons. Empty: the length of the service and of its add-ons.",
    )
    resource = serializers.PrimaryKeyRelatedField(
        queryset=Resource.objects.all(),
        required=False,
        allow_null=True,
        help_text="Empty: chosen automatically, the person's own unit first.",
    )
    price = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal(0),
        required=False,
        allow_null=True,
        help_text="A price for this visit instead of the price list's. Empty: the price list's, "
        "or in a change the visit's own.",
    )
    add_ons = AddOnInputSerializer(
        many=True,
        required=False,
        allow_null=True,
        help_text="The full list. Empty: in a change the visit keeps the ones it has.",
    )


def _add_on_requests(add_ons: list[dict[str, Any]] | None) -> list[AddOnRequest] | None:
    if add_ons is None:
        return None
    return [
        AddOnRequest(add_on["add_on"], add_on["without_time"], add_on.get("price"))
        for add_on in add_ons
    ]


def item_requests(items: list[dict[str, Any]]) -> list[ItemRequest]:
    return [
        ItemRequest(
            item["service"],
            item["staff_member"],
            item["starts_at"],
            item.get("duration_minutes"),
            item.get("resource"),
            item.get("price"),
            _add_on_requests(item.get("add_ons")),
        )
        for item in items
    ]


class VisitSerializer(TenantScopedSerializer[None]):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())
    note = serializers.CharField(required=False, allow_blank=True, default="")
    items = ItemInputSerializer(many=True, allow_empty=False)
    accept_warnings = serializers.BooleanField(
        default=False, help_text="Save despite the warnings (needs override_booking_rules)."
    )
    waitlist_entry = serializers.PrimaryKeyRelatedField(
        queryset=WaitlistEntry.objects.all(),
        required=False,
        allow_null=True,
        help_text="The client's waitlist entry this visit answers; it leaves the list with it.",
    )


class VisitChangeSerializer(TenantScopedSerializer[None]):
    version = serializers.IntegerField(
        help_text="The version the change started from; 409 when the visit changed meanwhile."
    )
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all(), required=False)
    note = serializers.CharField(required=False, allow_blank=True)
    items = ItemInputSerializer(many=True, required=False, allow_empty=False)
    accept_warnings = serializers.BooleanField(default=False)


class StatusChangeSerializer(serializers.Serializer[None]):
    version = serializers.IntegerField()
    status = serializers.ChoiceField(choices=BookingStatus.choices)
    cancel_reason = serializers.ChoiceField(
        choices=CancelReason.choices, required=False, allow_blank=True, default=""
    )
    cancel_note = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=500
    )
    notify_client = serializers.BooleanField(
        required=False,
        default=False,
        help_text='"Powiadom klientkę": a message when the salon cancels a visit that is ahead.',
    )
    package_items = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
        help_text='"Odlicz zabieg z karnetu", only with the status no_show: the visit services for '
        "which a treatment is taken from the client's karnet.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["package_items"] and attrs["status"] != BookingStatus.NO_SHOW:
            raise serializers.ValidationError(
                {"package_items": _("Only a no-show takes a treatment from a karnet.")}
            )
        return attrs


class PriceChangeSerializer(serializers.Serializer[None]):
    version = serializers.IntegerField(
        help_text="The version the change started from; 409 when the visit changed meanwhile."
    )
    item = serializers.IntegerField(help_text="The visit service whose price changes.")
    add_on = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="An add-on of that service (its id on the visit) whose price changes instead.",
    )
    price = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal(0),
        help_text="The new price; it replaces the copied price and range.",
    )


class CheckSerializer(TenantScopedSerializer[None]):
    items = ItemInputSerializer(many=True, allow_empty=False)
    booking = serializers.PrimaryKeyRelatedField(
        queryset=Booking.objects.all(),
        required=False,
        allow_null=True,
        help_text="The visit being changed, so it does not clash with itself.",
    )
    client = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(), required=False, allow_null=True
    )


class CalendarQuerySerializer(serializers.Serializer[None]):
    start = serializers.DateField(required=False, help_text="First day (salon time).")
    end = serializers.DateField(required=False, help_text="Last day, included.")
    changed_since = serializers.DateTimeField(
        required=False,
        help_text="Only visits changed after this moment, on any day and with any status "
        "(also deleted), so a calendar can drop a visit that moved away. Without it, "
        "start and end are needed.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if "changed_since" in attrs:
            return attrs
        start, end = attrs.get("start"), attrs.get("end")
        if start is None or end is None:
            raise serializers.ValidationError(_("Give the first and the last day."))
        if not 0 <= (end - start).days < MAX_RANGE_DAYS:
            raise serializers.ValidationError(
                _("Choose at most %(days)d days.") % {"days": MAX_RANGE_DAYS}
            )
        return attrs


class ClientQuerySerializer(TenantScopedSerializer[None]):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())


class LastServiceSerializer(serializers.Serializer[LastService]):
    service = serializers.IntegerField()
    staff_member = serializers.IntegerField(help_text="Who did it.")
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField()
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, help_text="Before discounts, which checkout takes again."
    )


class TreatmentSerializer(serializers.Serializer[Booking]):
    starts_at = serializers.DateTimeField(source="first_start")
    services = serializers.SerializerMethodField(help_text="Names, in the order of the visit.")

    def get_services(self, booking: Booking) -> list[str]:
        return [item.service.name for item in booking.items.all()]


class VisitSummarySerializer(serializers.Serializer[VisitSummary]):
    next_visit = serializers.DateTimeField(allow_null=True)
    completed = serializers.IntegerField()
    no_shows = serializers.IntegerField()
    spent = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        allow_null=True,
        help_text="Prices of completed visits; null without view_finance.",
    )


class MonthHoursSerializer(serializers.Serializer[None]):
    start = serializers.TimeField()
    end = serializers.TimeField()


class MonthPersonSerializer(serializers.Serializer[PersonDay]):
    staff_member = serializers.IntegerField()
    hours = serializers.SerializerMethodField(help_text="Her shifts that day, earliest first.")
    absent = serializers.BooleanField(help_text="Approved time off; hours are then empty.")
    absence_kind = serializers.ChoiceField(
        choices=TimeOffKind.choices,
        allow_null=True,
        help_text="Only for people who plan everyone's schedule and for the person herself.",
    )
    visits = serializers.IntegerField(help_text="Visits that take her time, by their start day.")
    free_minutes = serializers.IntegerField(help_text="Shift time without visits and blocks.")

    @extend_schema_field(MonthHoursSerializer(many=True))
    def get_hours(self, day: PersonDay) -> list[dict[str, str]]:
        return [{"start": start.isoformat(), "end": end.isoformat()} for start, end in day.hours]


class MonthBlockSerializer(serializers.Serializer[Occurrence]):
    title = serializers.CharField(source="block.title")
    color = serializers.CharField(source="block.kind.color")
    all_day = serializers.BooleanField(source="block.all_day")
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()


class MonthDaySerializer(serializers.Serializer[MonthDay]):
    date = serializers.DateField()
    opens_at = serializers.TimeField(allow_null=True, help_text="Empty when the salon is closed.")
    closes_at = serializers.TimeField(allow_null=True)
    closed_day = serializers.CharField(
        allow_null=True, help_text="The name of a closed day (holiday), if it is one."
    )
    people = MonthPersonSerializer(many=True)
    blocks = MonthBlockSerializer(many=True, help_text="Blocks for the whole team.")


class QuickSearchQuerySerializer(serializers.Serializer[None]):
    q = serializers.CharField(min_length=2, help_text="A few digits of the phone, or a name.")


class SeenVisitSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    version = serializers.IntegerField(help_text="The version of the visit that was seen.")


class SeenVisitsSerializer(serializers.Serializer[None]):
    bookings = SeenVisitSerializer(  # type: ignore[call-arg]
        many=True, allow_empty=False, max_length=500
    )


class NextVisitSerializer(serializers.Serializer[BookingItem]):
    booking = serializers.IntegerField(source="booking_id")
    starts_at = serializers.DateTimeField()
    service = serializers.IntegerField(source="service_id")
    staff_member = serializers.IntegerField(source="staff_member_id")


class QuickSearchResultSerializer(serializers.Serializer[dict[str, Any]]):
    client = BookingClientSerializer()
    next_visit = NextVisitSerializer(allow_null=True)


class FreeSlotsQuerySerializer(TenantScopedSerializer[None]):
    staff_member = serializers.PrimaryKeyRelatedField(queryset=StaffMember.objects.all())
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.all())
    date = serializers.DateField()
    duration_minutes = serializers.IntegerField(
        required=False, min_value=DURATION_STEP, max_value=MAX_DURATION
    )
    booking = serializers.PrimaryKeyRelatedField(
        queryset=Booking.objects.all(),
        required=False,
        help_text="The visit being moved, whose own time counts as free.",
    )


# --- Views -------------------------------------------------------------------------------------


class BookingFilter(filters.FilterSet):  # type: ignore[misc]
    client = filters.NumberFilter(field_name="client_id")
    status = filters.MultipleChoiceFilter(choices=BookingStatus.choices)

    class Meta:
        model = Booking
        fields = ["client", "status"]


class BookingPagination(PageNumberPagination):
    page_size = 50


def visit_history(booking: Booking) -> list[HistoryEntry]:
    """Changes of the visit, its services and their add-ons as one list, newest first.

    One save writes a row for the visit and one for each service and add-on; rows saved together
    by one person become one entry.
    """
    entries = [(entry, ("visit", booking.pk)) for entry in history_entries(booking)]
    rows = BookingItem.history.filter(booking_id=booking.pk)
    items = set(rows.values_list("id", flat=True))
    for item_id in items:
        for entry in entries_from_rows(BookingItem, rows.filter(id=item_id)):
            # Rows of other tables: negative even and odd ids keep the entry ids unique.
            entry.id = -2 * entry.id
            entries.append((entry, ("item", item_id)))
    extras = BookingItemAddOn.history.filter(booking_item_id__in=items)
    for add_on_id, name in dict(extras.order_by("history_id").values_list("id", "name")).items():
        for entry in entries_from_rows(BookingItemAddOn, extras.filter(id=add_on_id)):
            entry.id = -2 * entry.id - 1
            if entry.action == HistoryAction.DELETED:
                entry.changes.append(Change("add_on", gettext("Add-on"), name, None))
            entries.append((entry, ("add_on", add_on_id)))
    merged: list[tuple[HistoryEntry, set[tuple[str, int]]]] = []
    for entry, record in sorted(entries, key=lambda pair: pair[0].date):
        if merged:
            last, records = merged[-1]
            # One save writes each record once, so a second row of a record is a new change.
            if (
                record not in records
                and (last.user, last.by_client) == (entry.user, entry.by_client)
                and entry.date - last.date < SAME_CHANGE
            ):
                last.changes += entry.changes
                records.add(record)
                continue
        merged.append((entry, {record}))
    return [entry for entry, _records in merged[::-1]]


class BookingViewSet(
    TenantScopedViewSetMixin[Booking],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Booking],
):
    """Visits (CAL-1). The calendar reads ``calendar/``; the plain list is for a client's card."""

    queryset = with_first_visit(
        with_sale(
            Booking.objects.select_related("client", "tenant").prefetch_related(
                "items__service", "items__add_ons"
            )
        )
    )
    serializer_class = BookingSerializer
    permission_classes = [IsAuthenticated, CanBook]
    pagination_class = BookingPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = BookingFilter

    def get_queryset(self) -> QuerySet[Booking]:
        bookings = visible_visits(current_membership(self.request), super().get_queryset())
        if self.action == "list":
            bookings = (
                bookings.exclude(status=BookingStatus.DELETED)
                .annotate(first_start=Min("items__starts_at"))
                .order_by(F("first_start").desc(nulls_last=True), "-pk")
            )
        return bookings

    def _fresh(self, booking: Booking) -> Response:
        return Response(self.get_serializer(self.get_queryset().get(pk=booking.pk)).data)

    def _conflict(self, conflict: VersionConflict) -> Response:
        response = self._fresh(conflict.booking)
        response.status_code = status.HTTP_409_CONFLICT
        return response

    @extend_schema(request=VisitSerializer, responses={201: BookingSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Books a visit. Rules 1-2 give errors under ``items``; rules 3-4 give ``warnings``
        unless ``accept_warnings`` is set (with ``override_booking_rules``)."""
        data = VisitSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        booking = create_visit(
            current_membership(request),
            VisitData(
                values["client"],
                item_requests(values["items"]),
                values["note"],
                waitlist_entry=values.get("waitlist_entry"),
            ),
            values["accept_warnings"],
        )
        response = self._fresh(booking)
        response.status_code = status.HTTP_201_CREATED
        return response

    @extend_schema(
        request=VisitChangeSerializer, responses={200: BookingSerializer, 409: BookingSerializer}
    )
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Changes the visit. 409 with the current visit when it changed after ``version``."""
        booking = self.get_object()
        data = VisitChangeSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        changes = VisitChanges(
            version=values["version"],
            client=values.get("client"),
            items=item_requests(values["items"]) if "items" in values else None,
            note=values.get("note"),
        )
        try:
            booking = update_visit(
                current_membership(request), booking, changes, values["accept_warnings"]
            )
        except VersionConflict as conflict:
            return self._conflict(conflict)
        return self._fresh(booking)

    @extend_schema(
        request=StatusChangeSerializer, responses={200: BookingSerializer, 409: BookingSerializer}
    )
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Changes the status as DECISIONS.md "Appointment statuses" allows."""
        booking = self.get_object()
        data = StatusChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        try:
            booking = change_status(
                current_membership(request),
                booking,
                values["version"],
                values["status"],
                values["cancel_reason"],
                values["cancel_note"],
                values["notify_client"],
                values["package_items"],
            )
        except VersionConflict as conflict:
            return self._conflict(conflict)
        return self._fresh(booking)

    @extend_schema(
        request=PriceChangeSerializer, responses={200: BookingSerializer, 409: BookingSerializer}
    )
    @action(detail=True, methods=["patch"], url_path="price")
    def set_price(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Changes the price of one service of a planned visit (FIX-3), for whoever may change
        or close the visit."""
        booking = self.get_object()
        data = PriceChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        try:
            booking = change_price(
                current_membership(request),
                booking,
                values["version"],
                values["item"],
                values["price"],
                values.get("add_on"),
            )
        except VersionConflict as conflict:
            return self._conflict(conflict)
        return self._fresh(booking)

    @extend_schema(request=None, responses=HistoryEntrySerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        entries = visit_history(self.get_object())
        return Response([HistoryEntrySerializer(entry).data for entry in entries])

    @extend_schema(request=None, responses=TreatmentSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], url_path="previous-treatments", pagination_class=None)
    def previous_treatments(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """What the client had done on her last visits, for whoever does this one."""
        visits = previous_treatments(self.get_object())
        return Response([TreatmentSerializer(visit).data for visit in visits])

    @extend_schema(
        parameters=[CalendarQuerySerializer],
        responses=BookingSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def calendar(self, request: Request) -> Response:
        """Visits with a service between ``start`` and ``end`` (not deleted), or with
        ``changed_since`` every visit changed since then (ADR 008)."""
        query = CalendarQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        values = query.validated_data
        membership = current_membership(request)
        tenant = membership.tenant
        bookings = visible_visits(membership, Booking.objects.for_tenant(tenant))
        if "changed_since" in values:
            bookings = bookings.filter(
                Q(updated_at__gt=values["changed_since"])
                | with_changed_forms(values["changed_since"])
            )
        else:
            zone = ZoneInfo(tenant.time_zone)
            first = dt.datetime.combine(values["start"], dt.time(), zone)
            last = dt.datetime.combine(values["end"] + dt.timedelta(days=1), dt.time(), zone)
            in_range = BookingItem.objects.filter(starts_at__lt=last, ends_at__gt=first)
            bookings = bookings.exclude(status=BookingStatus.DELETED).filter(
                pk__in=in_range.values("booking_id")
            )
        bookings = with_sale(
            bookings.select_related("client", "tenant").prefetch_related(
                "items__service", "items__add_ons"
            )
        )
        bookings = with_first_visit(bookings).order_by("pk")
        return Response(self.get_serializer(bookings, many=True).data)

    @extend_schema(
        parameters=[CalendarQuerySerializer], responses=MonthDaySerializer(many=True), filters=False
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def month(self, request: Request) -> Response:
        """Every day of the range for the month view: who works, is away or has visits, her
        visit count and free time, and the blocks for the whole team (CAL-12)."""
        query = CalendarQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        values = query.validated_data
        if "start" not in values or "end" not in values:
            raise serializers.ValidationError(_("Give the first and the last day."))
        days = month_days(current_membership(request), values["start"], values["end"])
        return Response([MonthDaySerializer(day).data for day in days])

    @extend_schema(responses=BookingSerializer(many=True), filters=False)
    @action(detail=False, methods=["get"], url_path="online-news", pagination_class=None)
    def online_news(self, request: Request) -> Response:
        """Visits that clients booked or cancelled online and nobody has opened, newest first."""
        tenant = current_membership(request).tenant
        news = self.get_queryset().filter(pk__in=online_news(tenant).values("pk"))
        return Response(self.get_serializer(news.order_by("-updated_at", "-pk"), many=True).data)

    @extend_schema(request=SeenVisitsSerializer, responses={204: None})
    @action(detail=False, methods=["post"], url_path="online-news/seen")
    def online_news_seen(self, request: Request) -> Response:
        """Takes visits off the list for everyone. One that changed after ``version`` stays."""
        data = SeenVisitsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        mark_seen(
            current_membership(request).tenant,
            [(seen["id"], seen["version"]) for seen in data.validated_data["bookings"]],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        parameters=[ClientQuerySerializer], responses=VisitSummarySerializer, filters=False
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def summary(self, request: Request) -> Response:
        """The counters of a client's card: next visit, completed visits, no-shows, spend."""
        query = ClientQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        counters = summary(query.validated_data["client"])
        if not current_membership(request).has_perm(Perm.VIEW_FINANCE):
            counters.spent = None
        return Response(VisitSummarySerializer(counters).data)

    @extend_schema(
        parameters=[ClientQuerySerializer],
        responses=LastServiceSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"], url_path="last-services", pagination_class=None)
    def last_services(self, request: Request) -> Response:
        """For each service the client had: when, with whom, how long and for how much the last
        time, to suggest the price and the length of a new visit (UX-4)."""
        query = ClientQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        found = last_services(query.validated_data["client"])
        return Response([LastServiceSerializer(item).data for item in found])

    @extend_schema(
        parameters=[QuickSearchQuerySerializer],
        responses=QuickSearchResultSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"], url_path="quick-search", pagination_class=None)
    def quick_search(self, request: Request) -> Response:
        """Clients for the search in the header, with their next visit (CAL-7)."""
        query = QuickSearchQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        found = list(
            search(
                Client.objects.for_tenant(tenant).filter(is_archived=False),
                query.validated_data["q"],
            )[:QUICK_SEARCH_LIMIT]
        )
        upcoming = next_visits(found)
        results = [{"client": client, "next_visit": upcoming.get(client.pk)} for client in found]
        return Response([QuickSearchResultSerializer(result).data for result in results])

    @extend_schema(request=CheckSerializer, responses=PlanSerializer)
    @action(detail=False, methods=["post"])
    def check(self, request: Request) -> Response:
        """What saving would say, without saving: ends, chosen stations, errors and warnings.
        The visit form calls it while the person fills it in."""
        data = CheckSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        tenant = current_membership(request).tenant
        plan = plan_visit(tenant, item_requests(values["items"]), values.get("booking"))
        client = values.get("client")
        first = min(item["starts_at"] for item in values["items"])
        day = timezone.localdate(first, timezone=ZoneInfo(tenant.time_zone))
        services = [item["service"].pk for item in values["items"]]
        result = {
            "items": [
                {
                    "item": item.index,
                    "starts_at": item.request.starts_at,
                    "ends_at": item.ends_at,
                    "duration_minutes": item.duration_minutes,
                    "resource": item.resource.pk if item.resource else None,
                }
                for item in plan.items
            ],
            "conflicts": plan.errors,
            "item_conflicts": [
                {"message": message, "item": index}
                for message, index in zip(plan.errors, plan.error_items, strict=True)
            ],
            "warnings": [vars(warning) for warning in plan.warnings],
            "needs_guardian": client is not None and needs_guardian(tenant, client, services, day),
            "advice": advice_to_tell(
                tenant,
                client,
                [item["service"] for item in values["items"]],
                first,
                values.get("booking"),
            ),
        }
        return Response(PlanSerializer(result).data)

    @extend_schema(
        parameters=[FreeSlotsQuerySerializer],
        responses=FreeSlotSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"], url_path="free-slots", pagination_class=None)
    def free_slots(self, request: Request) -> Response:
        """Start times when the person is free for the service that day, every 5 minutes."""
        query = FreeSlotsQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        values = query.validated_data
        service = values["service"]
        duration = values.get("duration_minutes") or service.duration_minutes
        if not duration:
            raise serializers.ValidationError(
                {"duration_minutes": [_("Enter the length of the visit.")]}
            )
        slots = free_slots(
            current_membership(request).tenant,
            values["staff_member"],
            service,
            values["date"],
            duration,
            moving=values.get("booking"),
        )
        return Response([FreeSlotSerializer({"starts_at": slot}).data for slot in slots])
