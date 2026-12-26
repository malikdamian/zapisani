"""Visits (CAL-1): a booking for a client with one or more services in a row (ADR 003)."""

from typing import ClassVar, Self

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import (
    ArrayField,
    DateTimeRangeField,
    RangeBoundary,
    RangeOperators,
)
from django.db import models
from django.db.models import F, Func, Q
from django.utils.translation import gettext, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from clients.models import Client
from core.history import Change, display_value
from core.models import TenantScopedModel, User
from services.models import AddOn, Resource, Service
from staff.models import StaffMember


class BookingStatus(models.TextChoices):
    SCHEDULED = "scheduled", pgettext_lazy("visit status", "Scheduled")
    CONFIRMED = "confirmed", pgettext_lazy("visit status", "Confirmed")
    COMPLETED = "completed", pgettext_lazy("visit status", "Completed")
    CANCELLED_CLIENT = "cancelled_client", pgettext_lazy("visit status", "Cancelled by the client")
    CANCELLED_SALON = "cancelled_salon", pgettext_lazy("visit status", "Cancelled by the salon")
    NO_SHOW = "no_show", pgettext_lazy("visit status", "Did not come")
    DELETED = "deleted", pgettext_lazy("visit status", "Deleted")


# Only these take the person's and the station's time (ADR 003).
ACTIVE_STATUSES = frozenset(
    {BookingStatus.SCHEDULED, BookingStatus.CONFIRMED, BookingStatus.COMPLETED}
)
CANCELLED_STATUSES = frozenset({BookingStatus.CANCELLED_CLIENT, BookingStatus.CANCELLED_SALON})


class CancelReason(models.TextChoices):
    CLIENT = "client", pgettext_lazy("cancel reason", "Cancelled by the client")
    SALON = "salon", pgettext_lazy("cancel reason", "Cancelled by the salon")
    RESCHEDULED = "rescheduled", pgettext_lazy("cancel reason", "Moved to another time")
    OTHER = "other", pgettext_lazy("cancel reason", "Other reason")


class BookingSource(models.TextChoices):
    STAFF = "staff", _("Booked in the salon")
    ONLINE = "online", _("Booked online")


class BookingWarning(models.TextChoices):
    """Rules 3 and 4 of DECISIONS.md: a visit can be saved over them with a permission."""

    CLOSED = "closed", _("salon closed")
    OUTSIDE_OPENING_HOURS = "outside_opening_hours", _("outside opening hours")
    TIME_OFF = "time_off", _("time off")
    NO_SHIFT = "no_shift", _("not working that day")
    OUTSIDE_SHIFT = "outside_shift", _("outside the schedule")
    NOT_ASSIGNED = "not_assigned", _("service not assigned to the person")
    BLOCKED = "blocked", _("calendar block")


class Booking(TenantScopedModel):
    """A visit of a client. Never deleted: a visit made by mistake gets the status ``deleted``."""

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="bookings", verbose_name=_("client")
    )
    status = models.CharField(
        _("status"), max_length=20, choices=BookingStatus.choices, default=BookingStatus.SCHEDULED
    )
    cancel_reason = models.CharField(
        _("cancel reason"), max_length=20, choices=CancelReason.choices, blank=True, default=""
    )
    cancel_note = models.CharField(_("cancel note"), max_length=500, blank=True, default="")
    status_changed_at = models.DateTimeField(_("status changed at"), null=True, blank=True)
    status_changed_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("status changed by"),
    )
    note = models.TextField(_("note"), blank=True, default="")
    source = models.CharField(
        _("source"), max_length=10, choices=BookingSource.choices, default=BookingSource.STAFF
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("created by"),
    )
    # Booked or cancelled by the client online, and nobody at the salon has opened it since.
    is_online_news = models.BooleanField(_("online news"), default=False)
    # Raised with every change; an edit that started from an older version is refused (ADR 008).
    version = models.PositiveIntegerField(_("version"), default=1)
    # Since when it has its present time and services: advice "28 days before" is too late for a
    # visit moved to next week. Empty: since it was created.
    planned_at = models.DateTimeField(_("planned at"), null=True, blank=True)
    # Codes of the warnings the visit was saved over, comma-separated (BookingWarning).
    overridden_rules = models.CharField(_("saved despite"), max_length=200, blank=True, default="")

    # The entry itself says who changed the visit and when.
    history_hidden_fields: ClassVar[tuple[str, ...]] = (
        "version",
        "is_online_news",
        "planned_at",
        "status_changed_at",
        "status_changed_by",
        "created_by",
    )
    history_custom_fields: ClassVar[tuple[str, ...]] = ("overridden_rules",)

    class Meta:
        verbose_name = _("visit")
        verbose_name_plural = _("visits")
        ordering = ["pk"]
        indexes = [
            models.Index(fields=["tenant", "updated_at"]),
            models.Index(
                fields=["tenant"],
                condition=Q(is_online_news=True),
                name="bookings_online_news",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.client} #{self.pk}"

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def overridden_rule_codes(self) -> list[str]:
        return [code for code in self.overridden_rules.split(",") if code]

    @classmethod
    def history_custom_changes(cls, old: Self | None, new: Self) -> list[Change]:
        """The rules a visit was saved over, by name instead of code."""
        before = old.overridden_rules if old else ""
        if before == new.overridden_rules:
            return []
        return [
            Change(
                "overridden_rules",
                gettext("Saved despite"),
                warning_labels(before),
                warning_labels(new.overridden_rules),
            )
        ]


def warning_labels(codes: str) -> str | None:
    labels = [str(BookingWarning(code).label) for code in codes.split(",") if code]
    return ", ".join(labels) or None


class TsTzRange(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class BookingItem(TenantScopedModel):
    """One service of a visit, with its person, station and time."""

    booking = models.ForeignKey(
        Booking, on_delete=models.PROTECT, related_name="items", verbose_name=_("visit")
    )
    position = models.PositiveSmallIntegerField(_("position"), default=0)
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="+", verbose_name=_("service")
    )
    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        related_name="booking_items",
        verbose_name=_("staff member"),
    )
    resource = models.ForeignKey(
        Resource,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="booking_items",
        verbose_name=_("station"),
    )
    starts_at = models.DateTimeField(_("starts at"))
    ends_at = models.DateTimeField(_("ends at"))
    duration_minutes = models.PositiveIntegerField(_("duration (min)"))
    # Copied from the service when booked, so a later price change does not alter the visit.
    price = models.DecimalField(_("price"), max_digits=8, decimal_places=2)
    price_max = models.DecimalField(
        _("highest price"), max_digits=8, decimal_places=2, null=True, blank=True
    )
    # Copied from the booking status: a constraint can only read its own table (ADR 003).
    is_active = models.BooleanField(_("active"), default=True)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("booking", "position", "is_active")

    class Meta:
        verbose_name = _("visit service")
        verbose_name_plural = _("visit services")
        ordering = ["starts_at", "position", "pk"]
        indexes = [models.Index(fields=["tenant", "starts_at"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="bookings_item_ends_after_start"
            ),
            ExclusionConstraint(
                name="bookings_item_staff_free",
                expressions=[
                    (TsTzRange("starts_at", "ends_at", RangeBoundary()), RangeOperators.OVERLAPS),
                    ("staff_member", RangeOperators.EQUAL),
                ],
                condition=Q(is_active=True),
                deferrable=models.Deferrable.IMMEDIATE,
            ),
            ExclusionConstraint(
                name="bookings_item_resource_free",
                expressions=[
                    (TsTzRange("starts_at", "ends_at", RangeBoundary()), RangeOperators.OVERLAPS),
                    ("resource", RangeOperators.EQUAL),
                ],
                condition=Q(is_active=True, resource__isnull=False),
                deferrable=models.Deferrable.IMMEDIATE,
            ),
        ]

    def __str__(self) -> str:
        return f"{self.service} {self.starts_at:%Y-%m-%d %H:%M}"


class BookingItemAddOn(TenantScopedModel):
    """An extra of one service of a visit, done by its person at its station (ADR 015). The time
    of the service already includes the minutes."""

    booking_item = models.ForeignKey(
        BookingItem,
        on_delete=models.PROTECT,
        related_name="add_ons",
        verbose_name=_("visit service"),
    )
    add_on = models.ForeignKey(
        AddOn, on_delete=models.PROTECT, related_name="+", verbose_name=_("add-on")
    )
    # Copied when it is ticked, so a later change of the list does not alter the visit.
    name = models.CharField(_("name"), max_length=200)
    price = models.DecimalField(_("price"), max_digits=8, decimal_places=2)
    # 0 also when it was added without making the visit longer.
    extra_minutes = models.PositiveSmallIntegerField(_("extra minutes"), default=0)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("booking_item", "add_on")
    # Shown with the add-on's name: the history of a visit mixes the prices of several things.
    history_custom_fields: ClassVar[tuple[str, ...]] = ("name", "price", "extra_minutes")

    class Meta:
        verbose_name = _("add-on of a visit")
        verbose_name_plural = _("add-ons of a visit")
        ordering = ["add_on__position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["booking_item", "add_on"], name="bookings_item_add_on_once"
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0), name="bookings_item_add_on_price_not_negative"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def history_custom_changes(cls, old: Self | None, new: Self) -> list[Change]:
        def shown(version: Self, field: str) -> str | None:
            return display_value(cls._meta.get_field(field), version)  # type: ignore[arg-type]

        if old is None:
            return [
                Change("add_on", gettext("Add-on"), None, new.name),
                Change("add_on_price", _price_of(new), None, shown(new, "price")),
            ]
        changes = []
        if old.price != new.price:
            changes.append(
                Change("add_on_price", _price_of(new), shown(old, "price"), shown(new, "price"))
            )
        if old.extra_minutes != new.extra_minutes:
            label = gettext("%(name)s: extra minutes") % {"name": new.name}
            changes.append(
                Change("add_on_minutes", label, str(old.extra_minutes), str(new.extra_minutes))
            )
        return changes


def _price_of(add_on: BookingItemAddOn) -> str:
    return gettext("%(name)s: price") % {"name": add_on.name}


class WaitlistStatus(models.TextChoices):
    WAITING = "waiting", pgettext_lazy("waitlist", "Waiting")
    BOOKED = "booked", pgettext_lazy("waitlist", "Booked")
    CLOSED = "closed", pgettext_lazy("waitlist", "Taken off the list")


class WaitlistEntry(TenantScopedModel):
    """A client waiting for a time that is taken (DECISIONS.md "Waitlist"). Whether her last
    date has passed is worked out when read, so no job has to change the status."""

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="waitlist_entries", verbose_name=_("client")
    )
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="+", verbose_name=_("service")
    )
    duration_minutes = models.PositiveSmallIntegerField(
        _("duration (min)"), null=True, blank=True, help_text=_("Empty: the service's length.")
    )
    staff_members = models.ManyToManyField(
        StaffMember,
        blank=True,
        related_name="waitlist_entries",
        verbose_name=_("people"),
        help_text=_("Empty: anyone who does the service."),
    )
    date_from = models.DateField(_("from day"))
    date_to = models.DateField(_("to day"))
    # 0 is Monday, as in the opening hours; empty means any day.
    weekdays = ArrayField(
        models.PositiveSmallIntegerField(), default=list, blank=True, verbose_name=_("weekdays")
    )
    time_from = models.TimeField(_("from hour"), null=True, blank=True)
    time_to = models.TimeField(_("to hour"), null=True, blank=True)
    note = models.CharField(_("note"), max_length=500, blank=True, default="")
    status = models.CharField(
        _("status"),
        max_length=10,
        choices=WaitlistStatus.choices,
        default=WaitlistStatus.WAITING,
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="waitlist_entries",
        verbose_name=_("visit"),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("added by"),
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("created_by",)

    class Meta:
        verbose_name = _("waitlist entry")
        verbose_name_plural = _("waitlist entries")
        # The longest waiting client is called first.
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["tenant", "status", "date_to"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(date_to__gte=F("date_from")), name="bookings_waitlist_dates_in_order"
            ),
            models.CheckConstraint(
                condition=Q(time_from__isnull=True)
                | Q(time_to__isnull=True)
                | Q(time_to__gt=F("time_from")),
                name="bookings_waitlist_hours_in_order",
            ),
            models.CheckConstraint(
                condition=Q(status=WaitlistStatus.BOOKED, booking__isnull=False)
                | (~Q(status=WaitlistStatus.BOOKED) & Q(booking__isnull=True)),
                name="bookings_waitlist_booking_when_booked",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.client}: {self.service}"


class ReturnDecision(TenantScopedModel):
    """Hides a client from the list "Czas na wizytę" (DECISIONS.md "Time for the next visit").

    It belongs to her latest completed visit when it was made, so her next one ends it."""

    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        related_name="return_decisions",
        verbose_name=_("visit"),
    )
    # The day she is back on the list; empty: not before her next completed visit.
    hidden_until = models.DateField(_("hidden until"), null=True, blank=True)
    reason = models.CharField(_("reason"), max_length=500, blank=True, default="")
    # False once undone or replaced by a newer decision.
    is_active = models.BooleanField(_("active"), default=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("added by"),
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("created_by",)

    class Meta:
        verbose_name = _("return decision")
        verbose_name_plural = _("return decisions")
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["booking"],
                condition=Q(is_active=True),
                name="bookings_return_decision_one_active",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.booking}: {self.hidden_until or '-'}"


class ContactResult(models.TextChoices):
    OFFERED = "offered", pgettext_lazy("waitlist contact", "Time offered")
    NO_ANSWER = "no_answer", pgettext_lazy("waitlist contact", "No answer")
    DECLINED = "declined", pgettext_lazy("waitlist contact", "Declined")
    THINKING = "thinking", pgettext_lazy("waitlist contact", "Thinking it over")


class WaitlistContact(TenantScopedModel):
    """A call or a message to a waiting client, so nobody calls her twice."""

    entry = models.ForeignKey(
        WaitlistEntry,
        on_delete=models.PROTECT,
        related_name="contacts",
        verbose_name=_("waitlist entry"),
    )
    result = models.CharField(_("result"), max_length=10, choices=ContactResult.choices)
    # The time she was offered, if any: a refusal counts only for this one.
    starts_at = models.DateTimeField(_("offered time"), null=True, blank=True)
    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("staff member"),
    )
    message = models.ForeignKey(
        "messaging.Message",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="waitlist_contacts",
        verbose_name=_("message"),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("noted by"),
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("waitlist contact")
        verbose_name_plural = _("waitlist contacts")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.entry}: {self.get_result_display()}"
