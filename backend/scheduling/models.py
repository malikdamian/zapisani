from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import TenantScopedModel


class Weekday(models.IntegerChoices):
    MONDAY = 0, _("Monday")
    TUESDAY = 1, _("Tuesday")
    WEDNESDAY = 2, _("Wednesday")
    THURSDAY = 3, _("Thursday")
    FRIDAY = 4, _("Friday")
    SATURDAY = 5, _("Saturday")
    SUNDAY = 6, _("Sunday")


class OpeningHours(TenantScopedModel):
    """When the salon is open on a weekday; one row per weekday (see ``opening.py``)."""

    weekday = models.PositiveSmallIntegerField(_("weekday"), choices=Weekday.choices)
    # Kept while the day is closed, so opening it again brings the hours back.
    opens_at = models.TimeField(_("opens at"), null=True, blank=True)
    closes_at = models.TimeField(_("closes at"), null=True, blank=True)
    is_closed = models.BooleanField(pgettext_lazy("opening hours", "closed"), default=False)

    class Meta:
        verbose_name = _("opening hours")
        verbose_name_plural = _("opening hours")
        ordering = ["weekday"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "weekday"], name="unique_opening_weekday"),
            models.CheckConstraint(
                condition=Q(is_closed=True) | Q(opens_at__lt=F("closes_at")),
                name="opening_hours_open_before_close",
            ),
        ]

    def __str__(self) -> str:
        return str(Weekday(self.weekday).label)


class ClosedDay(TenantScopedModel):
    """A date the salon is closed although its weekday is open: a holiday or inventory."""

    date = models.DateField(_("date"))
    name = models.CharField(_("name"), max_length=100, blank=True, default="")
    is_archived = models.BooleanField(pgettext_lazy("closed day", "archived"), default=False)

    class Meta:
        verbose_name = _("closed day")
        verbose_name_plural = _("closed days")
        ordering = ["date"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "date"],
                condition=Q(is_archived=False),
                name="unique_active_closed_day",
            )
        ]

    def __str__(self) -> str:
        return f"{self.date} {self.name}".strip()


class ScheduleSettings(TenantScopedModel):
    """The business's rules for schedules and time off; one row per business."""

    time_off_requires_approval = models.BooleanField(_("time off requires approval"), default=True)

    class Meta:
        verbose_name = _("schedule settings")
        verbose_name_plural = _("schedule settings")
        constraints = [models.UniqueConstraint(fields=["tenant"], name="unique_schedule_settings")]

    def __str__(self) -> str:
        return str(self._meta.verbose_name)


class WorkShift(TenantScopedModel):
    """One shift of a person on a date, in the salon's local time (ADR 007).

    A split day has two shifts. Rules (opening hours, no overlaps) are in ``shifts.py``.
    """

    staff_member = models.ForeignKey(
        "staff.StaffMember",
        on_delete=models.PROTECT,
        related_name="shifts",
        verbose_name=_("person"),
    )
    date = models.DateField(_("date"))
    start_time = models.TimeField(_("start"))
    end_time = models.TimeField(_("end"))

    class Meta:
        verbose_name = _("shift")
        verbose_name_plural = _("shifts")
        ordering = ["date", "start_time", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_time__lt=F("end_time")), name="shift_starts_before_end"
            )
        ]
        indexes = [models.Index(fields=["tenant", "date"])]

    def __str__(self) -> str:
        return f"{self.date} {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class TimeOffKind(models.TextChoices):
    VACATION = "vacation", _("Vacation")
    SICK_LEAVE = "sick_leave", _("Sick leave")
    OTHER = "other", pgettext_lazy("time off", "Other")


class TimeOffStatus(models.TextChoices):
    REQUESTED = "requested", _("Requested")
    APPROVED = "approved", _("Approved")
    REJECTED = "rejected", _("Rejected")
    CANCELLED = "cancelled", _("Cancelled")


class TimeOff(TenantScopedModel):
    """Whole days a person is away (SVC-7). Rules are in ``time_off.py``.

    Only approved time off counts as away; it never changes the person's shifts.
    """

    staff_member = models.ForeignKey(
        "staff.StaffMember",
        on_delete=models.PROTECT,
        related_name="time_off",
        verbose_name=_("person"),
    )
    first_day = models.DateField(_("first day"))
    last_day = models.DateField(_("last day"))
    kind = models.CharField(_("kind"), max_length=20, choices=TimeOffKind.choices)
    status = models.CharField(_("status"), max_length=20, choices=TimeOffStatus.choices)
    note = models.CharField(_("note"), max_length=500, blank=True, default="")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("requested by"),
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("decided by"),
    )
    decided_at = models.DateTimeField(_("decided at"), null=True, blank=True)

    # The history entries already name who made each change and when.
    history_hidden_fields = ("requested_by", "decided_by", "decided_at")

    class Meta:
        verbose_name = _("time off")
        verbose_name_plural = _("time off")
        ordering = ["-first_day", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(first_day__lte=F("last_day")), name="time_off_first_day_not_after_last"
            )
        ]
        indexes = [models.Index(fields=["tenant", "first_day"])]

    def __str__(self) -> str:
        return f"{self.staff_member} {self.first_day}-{self.last_day}"


class BlockKind(TenantScopedModel):
    """A kind of calendar block, e.g. a break or the team meeting (W75). Seeded in ``blocks.py``."""

    name = models.CharField(_("name"), max_length=60)
    color = models.CharField(_("colour"), max_length=7, default="#868E96")
    default_minutes = models.PositiveSmallIntegerField(
        _("default length (minutes)"), null=True, blank=True
    )
    position = models.PositiveSmallIntegerField(_("position"), default=0)
    is_archived = models.BooleanField(_("archived"), default=False)

    class Meta:
        verbose_name = _("block kind")
        verbose_name_plural = _("block kinds")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "name"], name="block_kind_name_unique")
        ]

    def __str__(self) -> str:
        return self.name


class CalendarBlock(TenantScopedModel):
    """Time in the calendar without a client: a meeting, a break, a training (W75).

    A repeating block keeps its first occurrence and a rule; occurrences are computed when a
    range is read, and single ones are changed by ``CalendarBlockException`` (ADR 010).
    """

    kind = models.ForeignKey(
        BlockKind, on_delete=models.PROTECT, related_name="blocks", verbose_name=_("kind")
    )
    title = models.CharField(_("title"), max_length=100)
    note = models.CharField(_("note"), max_length=500, blank=True, default="")
    # The first occurrence. An all-day block runs from midnight to midnight in the salon.
    starts_at = models.DateTimeField(_("start"))
    ends_at = models.DateTimeField(_("end"))
    all_day = models.BooleanField(_("all day"), default=False)
    staff_members = models.ManyToManyField(
        "staff.StaffMember", blank=True, related_name="+", verbose_name=_("people")
    )
    # Everyone, also people added later; then ``staff_members`` is empty.
    whole_team = models.BooleanField(_("whole team"), default=False)
    # An RFC 5545 RRULE of the subset in ADR 010, e.g. "FREQ=MONTHLY;BYDAY=-1MO"; empty: once.
    rrule = models.CharField(_("repeat"), max_length=200, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("created by"),
    )
    is_archived = models.BooleanField(_("archived"), default=False)

    history_hidden_fields = ("created_by",)

    class Meta:
        verbose_name = _("calendar block")
        verbose_name_plural = _("calendar blocks")
        ordering = ["starts_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(starts_at__lt=F("ends_at")), name="block_starts_before_end"
            )
        ]
        indexes = [models.Index(fields=["tenant", "starts_at"])]

    def __str__(self) -> str:
        return self.title


class CalendarBlockException(TenantScopedModel):
    """One occurrence of a repeating block that was cancelled or moved ("Tylko ten")."""

    block = models.ForeignKey(
        CalendarBlock,
        on_delete=models.CASCADE,
        related_name="exceptions",
        verbose_name=_("block"),
    )
    original_start = models.DateTimeField(_("original start"))
    cancelled = models.BooleanField(_("cancelled"), default=False)
    starts_at = models.DateTimeField(_("new start"), null=True, blank=True)
    ends_at = models.DateTimeField(_("new end"), null=True, blank=True)

    class Meta:
        verbose_name = _("block exception")
        verbose_name_plural = _("block exceptions")
        ordering = ["original_start", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["block", "original_start"], name="block_exception_once"
            ),
            models.CheckConstraint(
                condition=Q(cancelled=True)
                | Q(starts_at__isnull=False, ends_at__isnull=False, starts_at__lt=F("ends_at")),
                name="block_exception_cancelled_or_moved",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.block} {self.original_start:%Y-%m-%d %H:%M}"
