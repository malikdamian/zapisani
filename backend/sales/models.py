"""Checkout (step 4, DECISIONS.md "Payments"): what was sold, to whom and how it was paid.

A sale is never edited: correcting it means voiding it and saving a new one (ADR 009).
"""

import datetime as dt
from decimal import Decimal
from typing import ClassVar

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from bookings.models import Booking, BookingItem, BookingItemAddOn
from clients.models import Client
from core.models import TenantScopedModel, User
from finance.models import Expense, PaymentMethod
from services.models import Service, ServiceVatRate
from staff.models import StaffMember

ZERO = Decimal(0)
not_negative = [MinValueValidator(ZERO)]


class SaleMethod(models.TextChoices):
    """How a sale is paid. "Free" is a flag on an item, not a method."""

    CASH = "cash", _("Cash")
    CARD = "card", _("Card")
    BLIK = "blik", "BLIK"
    TRANSFER = "transfer", _("Bank transfer")
    VOUCHER = "voucher", _("Voucher")
    # One treatment of a karnet; it covers one service in full (ADR 012).
    PACKAGE = "package", pgettext_lazy("payment method", "Karnet")


class SaleItemKind(models.TextChoices):
    SERVICE = "service", pgettext_lazy("sale item", "Service")
    PRODUCT = "product", pgettext_lazy("sale item", "Product")
    VOUCHER = "voucher", pgettext_lazy("sale item", "Voucher")
    PACKAGE = "package", pgettext_lazy("sale item", "Karnet")
    ADDON = "addon", pgettext_lazy("sale item", "Add-on")


# What a person does during a visit: their takings and commission (ADR 015).
WORK_KINDS = (SaleItemKind.SERVICE, SaleItemKind.ADDON)


class SalesSettings(TenantScopedModel):
    """The salon's checkout settings (Ustawienia); a business has at most one row."""

    voucher_validity_months = models.PositiveSmallIntegerField(
        _("voucher validity (months)"),
        default=12,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    bulk_payment_method = models.CharField(
        _("payment method when closing visits in bulk"),
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CARD,
    )
    free_items_earn_commission = models.BooleanField(
        _("free services earn commission"), default=False
    )

    class Meta:
        verbose_name = _("checkout settings")
        verbose_name_plural = _("checkout settings")
        constraints = [
            models.UniqueConstraint(fields=["tenant"], name="sales_settings_one_per_tenant"),
        ]

    def __str__(self) -> str:
        return str(self._meta.verbose_name)


class Sale(TenantScopedModel):
    """A closed visit or a front-desk sale. A visit has at most one sale that is not voided."""

    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales",
        verbose_name=_("visit"),
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales",
        verbose_name=_("client"),
    )
    # The day the money was taken: its revenue entries and the cash desk day.
    date = models.DateField(_("date"))
    # The day of the visit (or of the sale): commission counts in its month.
    performed_on = models.DateField(_("service date"))
    received_by = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("received by"),
    )
    total = models.DecimalField(
        _("total"), validators=not_negative, max_digits=10, decimal_places=2
    )
    note = models.TextField(_("note"), blank=True, default="")
    is_voided = models.BooleanField(_("voided"), default=False)
    void_reason = models.CharField(_("reason for voiding"), max_length=500, blank=True, default="")
    voided_at = models.DateTimeField(_("voided at"), null=True, blank=True)
    voided_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("voided by"),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("created by"),
    )

    # The entry itself says who changed the sale and when.
    history_hidden_fields: ClassVar[tuple[str, ...]] = ("voided_at", "voided_by", "created_by")

    class Meta:
        verbose_name = _("sale")
        verbose_name_plural = _("sales")
        ordering = ["-date", "-pk"]
        indexes = [
            models.Index(fields=["tenant", "date"], name="sales_sale_tenant_date"),
            models.Index(fields=["tenant", "performed_on"], name="sales_sale_tenant_performed"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["booking"],
                condition=Q(is_voided=False),
                name="sales_sale_one_active_per_visit",
            ),
            models.CheckConstraint(condition=Q(total__gte=0), name="sales_sale_total_not_negative"),
        ]

    def __str__(self) -> str:
        return f"{self.date} {self.total}"


class SaleItem(TenantScopedModel):
    """A service, add-on, product, voucher or karnet sold, with the prices and commission at the
    time of sale. An item of the kind package is money for a karnet: its whole price or an
    instalment."""

    sale = models.ForeignKey(
        Sale, on_delete=models.PROTECT, related_name="items", verbose_name=_("sale")
    )
    position = models.PositiveSmallIntegerField(_("position"), default=0)
    kind = models.CharField(_("kind"), max_length=10, choices=SaleItemKind.choices)
    # A voided sale lets the visit drop the service or add-on, and keeps its name and price.
    booking_item = models.ForeignKey(
        BookingItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sale_items",
        verbose_name=_("visit service"),
    )
    # An add-on of the visit; ``service`` is then the one it was added to.
    booking_add_on = models.ForeignKey(
        BookingItemAddOn,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sale_items",
        verbose_name=_("add-on of a visit"),
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("service"),
    )
    name = models.CharField(_("name"), max_length=200)
    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_items",
        verbose_name=pgettext_lazy("sale item", "person"),
    )
    list_price = models.DecimalField(
        _("list price"), validators=not_negative, max_digits=10, decimal_places=2
    )
    discount = models.DecimalField(
        _("discount"), default=ZERO, validators=not_negative, max_digits=10, decimal_places=2
    )
    price = models.DecimalField(
        _("price to pay"), validators=not_negative, max_digits=10, decimal_places=2
    )
    # Copied, so the accountant's summaries keep the rate of the day; empty for vouchers sold.
    vat_rate = models.CharField(
        _("VAT rate"), max_length=5, choices=ServiceVatRate.choices, blank=True, default=""
    )
    is_free = models.BooleanField(_("free"), default=False)
    purchase_cost = models.DecimalField(
        _("purchase cost"),
        null=True,
        blank=True,
        validators=not_negative,
        max_digits=10,
        decimal_places=2,
    )
    commission_rate = models.DecimalField(
        _("commission rate (%)"), max_digits=5, decimal_places=2, default=ZERO
    )
    commission_amount = models.DecimalField(
        _("commission"), default=ZERO, max_digits=10, decimal_places=2
    )
    # The voucher an item of the kind voucher sold.
    voucher = models.ForeignKey(
        "Voucher",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("voucher"),
    )
    # The karnet an item of the kind package paid for.
    package = models.ForeignKey(
        "Package",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_items",
        verbose_name=_("karnet"),
    )

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("sale", "position")

    class Meta:
        verbose_name = _("sale item")
        verbose_name_plural = _("sale items")
        ordering = ["position", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(price=F("list_price") - F("discount")),
                name="sales_item_price_is_list_minus_discount",
            ),
            models.CheckConstraint(
                condition=Q(discount__gte=0, discount__lte=F("list_price")),
                name="sales_item_discount_within_price",
            ),
            models.CheckConstraint(
                condition=Q(is_free=False) | Q(price=0), name="sales_item_free_costs_nothing"
            ),
            models.CheckConstraint(
                condition=Q(kind=SaleItemKind.VOUCHER, voucher__isnull=False)
                | (~Q(kind=SaleItemKind.VOUCHER) & Q(voucher__isnull=True)),
                name="sales_item_voucher_for_voucher_kind",
            ),
            models.CheckConstraint(
                condition=Q(kind=SaleItemKind.PACKAGE, package__isnull=False)
                | (~Q(kind=SaleItemKind.PACKAGE) & Q(package__isnull=True)),
                name="sales_item_package_for_package_kind",
            ),
            models.CheckConstraint(
                condition=Q(kind=SaleItemKind.ADDON) | Q(booking_add_on__isnull=True),
                name="sales_item_add_on_for_add_on_kind",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class SalePayment(TenantScopedModel):
    """One payment method of a sale: at most two, and one payment for each service that a karnet
    covers."""

    sale = models.ForeignKey(
        Sale, on_delete=models.PROTECT, related_name="payments", verbose_name=_("sale")
    )
    position = models.PositiveSmallIntegerField(_("position"), default=0)
    method = models.CharField(_("payment method"), max_length=20, choices=SaleMethod.choices)
    amount = models.DecimalField(
        _("amount"),
        validators=[MinValueValidator(Decimal("0.01"))],
        max_digits=10,
        decimal_places=2,
    )
    # What the client handed over in cash, to show the change.
    cash_received = models.DecimalField(
        _("cash received"),
        null=True,
        blank=True,
        validators=not_negative,
        max_digits=10,
        decimal_places=2,
    )
    # The voucher a payment of the method voucher used.
    voucher = models.ForeignKey(
        "Voucher",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="uses",
        verbose_name=_("voucher"),
    )
    # The service a payment of the method package covers, and the treatment it takes.
    sale_item = models.OneToOneField(
        SaleItem,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="package_payment",
        verbose_name=_("sale item"),
    )
    package_use = models.OneToOneField(
        "PackageUse",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payment",
        verbose_name=_("use of a karnet"),
    )

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("sale", "position", "sale_item")

    class Meta:
        verbose_name = _("sale payment")
        verbose_name_plural = _("sale payments")
        ordering = ["position", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="sales_payment_amount_positive"),
            models.CheckConstraint(
                condition=Q(cash_received__isnull=True)
                | Q(method=SaleMethod.CASH, cash_received__gte=F("amount")),
                name="sales_payment_cash_received_covers_cash",
            ),
            models.CheckConstraint(
                condition=Q(method=SaleMethod.VOUCHER, voucher__isnull=False)
                | (~Q(method=SaleMethod.VOUCHER) & Q(voucher__isnull=True)),
                name="sales_payment_voucher_for_voucher_method",
            ),
            models.CheckConstraint(
                condition=Q(
                    method=SaleMethod.PACKAGE, sale_item__isnull=False, package_use__isnull=False
                )
                | (
                    ~Q(method=SaleMethod.PACKAGE)
                    & Q(sale_item__isnull=True, package_use__isnull=True)
                ),
                name="sales_payment_use_for_package_method",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.method} {self.amount}"

    @property
    def change(self) -> Decimal | None:
        return None if self.cash_received is None else self.cash_received - self.amount


class VoucherKind(models.TextChoices):
    AMOUNT = "amount", _("Amount voucher")
    SERVICE = "service", _("Service voucher")


class VoucherStatus(models.TextChoices):
    ACTIVE = "active", pgettext_lazy("voucher status", "Active")
    USED = "used", pgettext_lazy("voucher status", "Used")
    EXPIRED = "expired", pgettext_lazy("voucher status", "Expired")
    VOIDED = "voided", pgettext_lazy("voucher status", "Voided")


class Voucher(TenantScopedModel):
    """A gift voucher (DECISIONS.md "Vouchers"). Its revenue is counted when it is sold; using it
    is a ``SalePayment`` with the method voucher that only lowers the balance.

    A service voucher pays its service once, whatever the service costs by then.
    """

    code = models.CharField(_("code"), max_length=20)
    kind = models.CharField(
        _("kind"), max_length=10, choices=VoucherKind.choices, default=VoucherKind.AMOUNT
    )
    value = models.DecimalField(
        _("value"), max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("service"),
    )
    balance = models.DecimalField(
        _("balance"), max_digits=10, decimal_places=2, default=ZERO, validators=not_negative
    )
    valid_until = models.DateField(_("valid until"))
    buyer = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="vouchers_bought",
        verbose_name=_("bought by"),
    )
    recipient_name = models.CharField(_("for whom"), max_length=200, blank=True, default="")
    # Set when the recipient is a client, so the voucher shows first at her checkout (FIX-4).
    recipient = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="vouchers_received",
        verbose_name=_("for client"),
    )
    # Empty for a paper voucher sold before the switch-over: it brought no revenue here.
    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="vouchers_sold",
        verbose_name=_("sold in"),
    )
    is_voided = models.BooleanField(pgettext_lazy("voucher", "voided"), default=False)
    void_reason = models.CharField(_("reason for voiding"), max_length=500, blank=True, default="")
    voided_at = models.DateTimeField(_("voided at"), null=True, blank=True)
    voided_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("voided by"),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("created by"),
    )

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("voided_at", "voided_by", "created_by")

    class Meta:
        verbose_name = _("voucher")
        verbose_name_plural = _("vouchers")
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "code"], name="sales_voucher_unique_code"),
            models.CheckConstraint(
                condition=Q(balance__gte=0, balance__lte=F("value")),
                name="sales_voucher_balance_within_value",
            ),
            models.CheckConstraint(
                condition=Q(kind=VoucherKind.AMOUNT, service__isnull=True)
                | Q(kind=VoucherKind.SERVICE, service__isnull=False),
                name="sales_voucher_service_for_service_kind",
            ),
        ]

    def __str__(self) -> str:
        return self.code

    def status_on(self, day: dt.date) -> VoucherStatus:
        if self.is_voided:
            return VoucherStatus.VOIDED
        if self.balance <= 0:
            return VoucherStatus.USED
        if self.valid_until < day:
            return VoucherStatus.EXPIRED
        return VoucherStatus.ACTIVE


MAX_TREATMENTS = 100
one_to_max_treatments = [MinValueValidator(1), MaxValueValidator(MAX_TREATMENTS)]


class PackageOffer(TenantScopedModel):
    """A kind of karnet the salon sells (DECISIONS.md "Karnety"). Archived, never deleted."""

    name = models.CharField(_("name"), max_length=200)
    # All with one VAT rate: a karnet is sold with a single rate (packages.check_offer_vat).
    services = models.ManyToManyField(Service, related_name="+", verbose_name=_("services"))
    treatments = models.PositiveSmallIntegerField(
        _("number of treatments"), validators=one_to_max_treatments
    )
    price = models.DecimalField(
        _("price"), max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    validity_months = models.PositiveSmallIntegerField(
        _("validity (months)"),
        default=18,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    is_archived = models.BooleanField(pgettext_lazy("karnet", "archived"), default=False)

    class Meta:
        verbose_name = _("kind of karnet")
        verbose_name_plural = _("kinds of karnety")
        ordering = [Lower("name"), "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant",
                Lower("name"),
                condition=Q(is_archived=False),
                name="sales_packageoffer_unique_active_name",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class PackageStatus(models.TextChoices):
    ACTIVE = "active", pgettext_lazy("karnet status", "Active")
    USED = "used", pgettext_lazy("karnet status", "Used")
    EXPIRED = "expired", pgettext_lazy("karnet status", "Expired")
    ENDED = "ended", pgettext_lazy("karnet status", "Ended")


class Package(TenantScopedModel):
    """A karnet: treatments one client pays for up front. The terms are copied from the offer at
    the sale. Treatments left, the amount paid and the status are counted, never stored
    (``packages.with_counts``)."""

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="packages", verbose_name=_("client")
    )
    # Empty for a karnet sold before the switch-over that matches no kind.
    offer = models.ForeignKey(
        PackageOffer,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="packages",
        verbose_name=_("kind of karnet"),
    )
    # The sale that sold it; empty for one sold before the switch-over.
    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="packages_sold",
        verbose_name=_("sale"),
    )
    name = models.CharField(_("name"), max_length=200)
    services = models.ManyToManyField(Service, related_name="+", verbose_name=_("services"))
    treatments = models.PositiveSmallIntegerField(
        _("number of treatments"), validators=one_to_max_treatments
    )
    price = models.DecimalField(
        _("price"), max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    # Money taken before the switch-over; the rest is in the sales.
    paid_before = models.DecimalField(
        _("paid before the switch-over"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )
    vat_rate = models.CharField(_("VAT rate"), max_length=5, choices=ServiceVatRate.choices)
    valid_until = models.DateField(_("valid until"))
    note = models.TextField(_("note"), blank=True, default="")
    ended_at = models.DateTimeField(_("ended at"), null=True, blank=True)
    ended_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("ended by"),
    )
    end_reason = models.CharField(_("reason for ending"), max_length=500, blank=True, default="")
    refund = models.OneToOneField(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="refunded_package",
        verbose_name=_("refund"),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("created by"),
    )

    # The entry itself says who ended the karnet and when.
    history_hidden_fields: ClassVar[tuple[str, ...]] = ("sale", "ended_by", "refund", "created_by")

    class Meta:
        verbose_name = _("karnet")
        verbose_name_plural = _("karnety")
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(treatments__gte=1), name="sales_package_has_treatments"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class PackageUseKind(models.TextChoices):
    TREATMENT = "treatment", pgettext_lazy("karnet use", "Treatment")
    NO_SHOW = "no_show", pgettext_lazy("karnet use", "No-show")
    EARLIER = "earlier", pgettext_lazy("karnet use", "Used before the switch-over")
    CORRECTION = "correction", pgettext_lazy("karnet use", "Correction")


class PackageUse(TenantScopedModel):
    """Treatments taken from a karnet; a correction below zero gives some back."""

    package = models.ForeignKey(
        Package, on_delete=models.PROTECT, related_name="uses", verbose_name=_("karnet")
    )
    kind = models.CharField(_("kind"), max_length=10, choices=PackageUseKind.choices)
    count = models.SmallIntegerField(_("number of treatments"), default=1)
    # Kept, so the values of all treatments add up to the price whatever is corrected later.
    value = models.DecimalField(_("value"), max_digits=10, decimal_places=2)
    date = models.DateField(_("date"))
    # Empty also when the use was cancelled and the visit dropped the service.
    booking_item = models.ForeignKey(
        BookingItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="package_uses",
        verbose_name=_("visit service"),
    )
    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=pgettext_lazy("karnet use", "person"),
    )
    # Why the number was corrected.
    note = models.CharField(_("note"), max_length=500, blank=True, default="")
    is_cancelled = models.BooleanField(pgettext_lazy("karnet use", "cancelled"), default=False)
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("created by"),
    )

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("package", "created_by")

    class Meta:
        verbose_name = _("use of a karnet")
        verbose_name_plural = _("uses of karnety")
        ordering = ["date", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(count__gte=1) | (Q(kind=PackageUseKind.CORRECTION) & Q(count__lte=-1)),
                name="sales_packageuse_count_not_zero",
            ),
            models.UniqueConstraint(
                fields=["booking_item"],
                condition=Q(is_cancelled=False),
                name="sales_packageuse_one_per_visit_service",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.date} {self.count}"
