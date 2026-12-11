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
