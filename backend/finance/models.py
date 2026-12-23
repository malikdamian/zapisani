import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import OrderedModel, TenantScopedModel

from .attachments import FILE_TYPES

CENT = Decimal("0.01")


class SystemGroup(models.TextChoices):
    STAFF = "staff", _("Staff costs")


class SystemCategory(models.TextChoices):
    REFUNDS = "refunds", _("Refunds to clients")


class ExpenseGroup(OrderedModel):
    """The upper level of expense categories, e.g. "Utrzymanie lokalu"."""

    name = models.CharField(_("name"), max_length=100)
    # Set for groups the app fills itself: people cannot archive them or add categories by hand.
    system_key = models.CharField(
        _("system key"), max_length=20, choices=SystemGroup.choices, blank=True, default=""
    )

    history_hidden_fields = ("position", "system_key")

    class Meta:
        verbose_name = _("expense group")
        verbose_name_plural = _("expense groups")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant", Lower("name"), name="finance_expensegroup_unique_name"
            ),
            models.UniqueConstraint(
                fields=["tenant", "system_key"],
                condition=~Q(system_key=""),
                name="finance_expensegroup_unique_system_key",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_system(self) -> bool:
        return bool(self.system_key)


class ExpenseCategory(OrderedModel):
    """The lower level, e.g. "Czynsz za wynajem"."""

    group = models.ForeignKey(
        ExpenseGroup, on_delete=models.PROTECT, related_name="categories", verbose_name=_("group")
    )
    name = models.CharField(_("name"), max_length=100)
    at_cash_desk = models.BooleanField(_("available at the cash desk"), default=False)
    # Set for the category the app finds by itself; people may rename, move and use it.
    system_key = models.CharField(
        _("system key"), max_length=20, choices=SystemCategory.choices, blank=True, default=""
    )

    history_hidden_fields = ("position", "system_key")

    class Meta:
        verbose_name = _("expense category")
        verbose_name_plural = _("expense categories")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "group", Lower("name"), name="finance_expensecategory_unique_name"
            ),
            models.UniqueConstraint(
                fields=["tenant", "system_key"],
                condition=~Q(system_key=""),
                name="finance_expensecategory_unique_system_key",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_selectable(self) -> bool:
        """New expenses can go only to active categories the app does not fill itself."""
        return not (self.is_archived or self.group.is_archived or self.group.is_system)


class PaymentMethod(models.TextChoices):
    CASH = "cash", _("Cash")
    CARD = "card", _("Card")
    TRANSFER = "transfer", _("Bank transfer")
    BLIK = "blik", "BLIK"


class VatRate(models.TextChoices):
    RATE_23 = "23", "23%"
    RATE_8 = "8", "8%"
    OTHER = "other", _("Other")


VAT_PERCENT: dict[str, Decimal] = {VatRate.RATE_23: Decimal(23), VatRate.RATE_8: Decimal(8)}


def net_from_gross(gross: Decimal, rate: str) -> Decimal | None:
    """The net amount inside a gross amount, for the rates the app knows.

    VAT is a percentage of the net amount, as on Polish invoices: 100 zł at 23% is 81.30 net
    and 18.70 VAT.
    """
    percent = VAT_PERCENT.get(rate)
    if percent is None:
        return None
    return (gross * 100 / (100 + percent)).quantize(CENT, rounding=ROUND_HALF_UP)


class Expense(TenantScopedModel):
    date = models.DateField(_("date"))
    gross_amount = models.DecimalField(
        _("gross amount"), max_digits=10, decimal_places=2, validators=[MinValueValidator(CENT)]
    )
    net_amount = models.DecimalField(
        _("net amount"),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(0))],
    )
    vat_rate = models.CharField(
        _("VAT rate"), max_length=5, choices=VatRate.choices, blank=True, default=""
    )
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name="expenses",
        verbose_name=pgettext_lazy("expense", "category"),
    )
    supplier = models.CharField(_("supplier"), max_length=200, blank=True, default="")
    payment_method = models.CharField(
        _("payment method"), max_length=20, choices=PaymentMethod.choices
    )
    # Cash taken from the salon's cash box, so the cash desk counts it; only with cash.
    from_cash_box = models.BooleanField(_("paid from the cash box"), default=False)
    staff_member = models.ForeignKey(
        "staff.StaffMember",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("paid by"),
    )
    description = models.TextField(_("description"), blank=True, default="")
    # Empty for expenses the app adds itself (e.g. recurring ones).
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("added by"),
    )
    is_archived = models.BooleanField(pgettext_lazy("expense", "archived"), default=False)

    # The history entry of the new record already names its author.
    history_hidden_fields = ("created_by",)

    class Meta:
        verbose_name = _("expense")
        verbose_name_plural = _("expenses")
        ordering = ["-date", "-pk"]
        indexes = [models.Index(fields=["tenant", "date"], name="finance_expense_tenant_date")]
        constraints = [
            models.CheckConstraint(
                condition=Q(net_amount__isnull=True) | Q(net_amount__lte=F("gross_amount")),
                name="finance_expense_net_not_above_gross",
            ),
            models.CheckConstraint(
                condition=Q(from_cash_box=False) | Q(payment_method=PaymentMethod.CASH),
                name="finance_expense_cash_box_only_cash",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.date} {self.supplier or self.category}"

    @property
    def vat_amount(self) -> Decimal | None:
        return None if self.net_amount is None else self.gross_amount - self.net_amount


def attachment_path(attachment: ExpenseAttachment, filename: str) -> str:
    """A random name: the name people give a file never becomes a path on the server."""
    extension = FILE_TYPES[attachment.content_type].extension
    return f"tenants/{attachment.tenant_id}/expenses/{uuid.uuid4().hex}{extension}"


class ExpenseAttachment(TenantScopedModel):
    """An invoice or receipt. Served only through the API, to people who may see finances."""

    expense = models.ForeignKey(
        Expense, on_delete=models.PROTECT, related_name="attachments", verbose_name=_("expense")
    )
    file = models.FileField(_("file"), upload_to=attachment_path, max_length=255)
    name = models.CharField(_("file name"), max_length=255)
    content_type = models.CharField(_("file type"), max_length=100)
    size = models.PositiveIntegerField(_("size"))
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("added by"),
    )
    # A removed attachment is hidden, but its file stays (no hard deletes).
    is_archived = models.BooleanField(pgettext_lazy("attachment", "removed"), default=False)

    history_hidden_fields = ("file", "content_type", "size", "created_by")

    class Meta:
        verbose_name = _("expense attachment")
        verbose_name_plural = _("expense attachments")
        ordering = ["created_at", "pk"]

    def __str__(self) -> str:
        return self.name


class StaffCost(TenantScopedModel):
    """What the salon paid out for one person in one month; the total is the sum of the amounts.

    Salary and commission count as paid to the person, ZUS as paid to ZUS and tax as paid to the
    tax office, so the total is the money that left the salon (docs/DECISIONS.md, Finance).
    """

    AMOUNT_FIELDS = ("base_salary", "commission", "zus", "tax", "other")
    # They never change, and the history drawer already names the person and the month.
    history_hidden_fields = ("staff_member", "month")

    staff_member = models.ForeignKey(
        "staff.StaffMember",
        on_delete=models.PROTECT,
        related_name="costs",
        verbose_name=pgettext_lazy("staff cost", "person"),
    )
    # The first day of the month.
    month = models.DateField(_("month"))
    base_salary = models.DecimalField(
        _("base salary"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )
    commission = models.DecimalField(
        _("commission"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )
    zus = models.DecimalField(
        "ZUS",
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )
    tax = models.DecimalField(
        _("tax"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )
    other = models.DecimalField(
        pgettext_lazy("staff cost", "other"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )

    class Meta:
        verbose_name = _("staff cost")
        verbose_name_plural = _("staff costs")
        ordering = ["-month", "staff_member"]
        indexes = [models.Index(fields=["tenant", "month"], name="finance_staffcost_tenant_month")]
        constraints = [
            models.UniqueConstraint(
                fields=["staff_member", "month"], name="finance_staffcost_one_per_month"
            ),
            models.CheckConstraint(condition=Q(month__day=1), name="finance_staffcost_month_start"),
            models.CheckConstraint(
                condition=Q(
                    base_salary__gte=0, commission__gte=0, zus__gte=0, tax__gte=0, other__gte=0
                ),
                name="finance_staffcost_amounts_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff_member} {self.month:%Y-%m}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)

    @property
    def total(self) -> Decimal:
        return sum((getattr(self, field) for field in self.AMOUNT_FIELDS), Decimal(0))


class Frequency(models.TextChoices):
    MONTHLY = "monthly", _("Monthly")
    QUARTERLY = "quarterly", _("Quarterly")
    YEARLY = "yearly", _("Yearly")


class RecurringExpense(TenantScopedModel):
    """A fixed cost (e.g. rent) that becomes an expense to confirm on each due date.

    The day of the month comes from the first due date; days 29 to 31 fall on the last day of
    shorter months. Archived instead of deleted; an archived one stops making new entries.
    """

    name = models.CharField(_("name"), max_length=200)
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name="recurring_expenses",
        verbose_name=pgettext_lazy("expense", "category"),
    )
    gross_amount = models.DecimalField(
        _("gross amount"), max_digits=10, decimal_places=2, validators=[MinValueValidator(CENT)]
    )
    vat_rate = models.CharField(
        _("VAT rate"), max_length=5, choices=VatRate.choices, blank=True, default=""
    )
    supplier = models.CharField(_("supplier"), max_length=200, blank=True, default="")
    payment_method = models.CharField(
        _("payment method"), max_length=20, choices=PaymentMethod.choices
    )
    frequency = models.CharField(_("frequency"), max_length=20, choices=Frequency.choices)
    first_due_date = models.DateField(_("first payment date"))
    end_date = models.DateField(_("end date"), null=True, blank=True)
    is_archived = models.BooleanField(pgettext_lazy("recurring expense", "archived"), default=False)

    class Meta:
        verbose_name = _("recurring expense")
        verbose_name_plural = _("recurring expenses")
        ordering = ["name", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("first_due_date")),
                name="finance_recurringexpense_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class OccurrenceStatus(models.TextChoices):
    PENDING = "pending", _("To confirm")
    CONFIRMED = "confirmed", _("Confirmed")
    SKIPPED = "skipped", _("Skipped")


class RecurringExpenseOccurrence(TenantScopedModel):
    """One due date of a recurring expense. It becomes an ``Expense`` only when confirmed, so
    entries to confirm never count in lists or totals."""

    recurring_expense = models.ForeignKey(
        RecurringExpense,
        on_delete=models.PROTECT,
        related_name="occurrences",
        verbose_name=_("recurring expense"),
    )
    due_date = models.DateField(_("due date"))
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=OccurrenceStatus.choices,
        default=OccurrenceStatus.PENDING,
    )
    expense = models.OneToOneField(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="recurring_occurrence",
        verbose_name=_("expense"),
    )

    class Meta:
        verbose_name = _("recurring expense entry")
        verbose_name_plural = _("recurring expense entries")
        ordering = ["due_date", "pk"]
        indexes = [models.Index(fields=["tenant", "status"], name="finance_occur_tenant_status")]
        constraints = [
            models.UniqueConstraint(
                fields=["recurring_expense", "due_date"], name="finance_occurrence_one_per_date"
            ),
            models.CheckConstraint(
                condition=Q(status=OccurrenceStatus.CONFIRMED, expense__isnull=False)
                | (~Q(status=OccurrenceStatus.CONFIRMED) & Q(expense__isnull=True)),
                name="finance_occurrence_expense_when_confirmed",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.recurring_expense} {self.due_date}"


class RevenueKey(models.TextChoices):
    """Sources checkout writes to (ADR 009). People rename them but cannot archive them."""

    TREATMENTS = "treatments", _("Treatments")
    PRODUCTS = "products", _("Products")
    VOUCHERS = "vouchers", _("Vouchers")
    PACKAGES = "packages", _("Karnety")


class RevenueSource(OrderedModel):
    """Where revenue comes from, e.g. "Zabiegi" or "Sprzedaż kosmetyków"."""

    name = models.CharField(_("name"), max_length=100)
    tracks_purchase_cost = models.BooleanField(_("records the purchase cost"), default=False)
    system_key = models.CharField(
        _("system key"), max_length=20, choices=RevenueKey.choices, blank=True, default=""
    )

    history_hidden_fields = ("position", "system_key")

    class Meta:
        verbose_name = _("revenue source")
        verbose_name_plural = _("revenue sources")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant", Lower("name"), name="finance_revenuesource_unique_name"
            ),
            models.UniqueConstraint(
                fields=["tenant", "system_key"],
                condition=~Q(system_key=""),
                name="finance_revenuesource_unique_system_key",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_system(self) -> bool:
        return bool(self.system_key)


class Revenue(TenantScopedModel):
    """Revenue of one day, or of a whole month (then dated on the month's first day)."""

    date = models.DateField(_("date"))
    is_whole_month = models.BooleanField(_("whole month"), default=False)
    source = models.ForeignKey(
        RevenueSource,
        on_delete=models.PROTECT,
        related_name="revenues",
        verbose_name=pgettext_lazy("revenue", "source"),
    )
    gross_amount = models.DecimalField(
        _("gross amount"), max_digits=10, decimal_places=2, validators=[MinValueValidator(CENT)]
    )
    # What the sold products cost the salon; information only, never counted as an expense.
    purchase_cost = models.DecimalField(
        _("purchase cost"),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(0))],
    )
    payment_method = models.CharField(
        _("payment method"), max_length=20, choices=PaymentMethod.choices, blank=True, default=""
    )
    staff_member = models.ForeignKey(
        "staff.StaffMember",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("received by"),
    )
    note = models.TextField(_("note"), blank=True, default="")
    # Set for entries checkout writes (ADR 009): they change only with their sale.
    sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revenue_entries",
        verbose_name=_("sale"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("added by"),
    )
    is_archived = models.BooleanField(pgettext_lazy("revenue", "archived"), default=False)

    history_hidden_fields = ("created_by", "sale")

    class Meta:
        verbose_name = _("revenue")
        verbose_name_plural = _("revenue entries")
        ordering = ["-date", "-pk"]
        indexes = [models.Index(fields=["tenant", "date"], name="finance_revenue_tenant_date")]
        constraints = [
            models.CheckConstraint(
                condition=Q(is_whole_month=False) | Q(date__day=1),
                name="finance_revenue_whole_month_on_first_day",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.date} {self.source}"

    @property
    def margin(self) -> Decimal | None:
        return None if self.purchase_cost is None else self.gross_amount - self.purchase_cost


class CashDayClose(TenantScopedModel):
    """The cash box counted at the end of a day.

    The amounts stay as they were at closing. Reopening the day archives the close, so the
    day can be corrected and closed again.
    """

    date = models.DateField(_("date"))
    opening_cash = models.DecimalField(
        _("cash at the start of the day"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal(0))],
    )
    expected_cash = models.DecimalField(_("expected cash"), max_digits=10, decimal_places=2)
    counted_cash = models.DecimalField(
        _("counted cash"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal(0))],
    )
    left_cash = models.DecimalField(
        _("cash left for the next day"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(0))],
    )
    staff_member = models.ForeignKey(
        "staff.StaffMember",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("closed by"),
    )
    note = models.TextField(_("note"), blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("added by"),
    )
    is_archived = models.BooleanField(pgettext_lazy("cash day close", "reopened"), default=False)

    history_hidden_fields = ("created_by",)

    class Meta:
        verbose_name = _("cash day close")
        verbose_name_plural = _("cash day closes")
        ordering = ["-date", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "date"],
                condition=Q(is_archived=False),
                name="finance_cashdayclose_one_per_day",
            ),
            models.CheckConstraint(
                condition=Q(left_cash__lte=F("counted_cash")),
                name="finance_cashdayclose_left_within_counted",
            ),
        ]

    def __str__(self) -> str:
        return str(self.date)

    @property
    def difference(self) -> Decimal:
        return self.counted_cash - self.expected_cash

    @property
    def taken_out(self) -> Decimal:
        return self.counted_cash - self.left_cash
