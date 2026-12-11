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
