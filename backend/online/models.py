"""Online booking (DECISIONS.md, "Online booking"; ADR 016 and 017)."""

import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from core.models import TenantScopedModel
from finance.attachments import FILE_TYPES
from staff.models import hex_color

DEFAULT_COLOR = "#96475A"


def logo_path(settings: OnlineBookingSettings, filename: str) -> str:
    """A random name: the name people give a file never becomes a path on the server."""
    extension = FILE_TYPES[settings.logo_type].extension
    return f"tenants/{settings.tenant_id}/online/{uuid.uuid4().hex}{extension}"


class OnlineBookingSettings(TenantScopedModel):
    """What the salon's public page offers and says; a business has at most one row."""

    is_enabled = models.BooleanField(_("online booking is on"), default=False)
    min_notice_hours = models.PositiveSmallIntegerField(
        _("shortest notice (hours)"), default=3, validators=[MaxValueValidator(168)]
    )
    max_days_ahead = models.PositiveSmallIntegerField(
        _("days ahead"),
        default=60,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
    )
    cancel_limit_hours = models.PositiveSmallIntegerField(
        _("online cancelling ends (hours before the visit)"),
        default=24,
        validators=[MaxValueValidator(168)],
    )
    max_open_visits = models.PositiveSmallIntegerField(
        _("open online visits per phone number"),
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
    )
    # 0 switches this limit off.
    same_service_days = models.PositiveSmallIntegerField(
        _("days between two online visits of the same service"),
        default=7,
        validators=[MaxValueValidator(90)],
    )
    # Each code costs the salon an SMS, so a flood of requests has a price limit.
    daily_sms_codes = models.PositiveSmallIntegerField(
        _("SMS codes per day"),
        default=50,
        validators=[MinValueValidator(1), MaxValueValidator(1000)],
    )
    color = models.CharField(
        _("colour"), max_length=7, default=DEFAULT_COLOR, validators=[hex_color]
    )
    welcome_text = models.CharField(_("welcome text"), max_length=500, blank=True, default="")
    privacy_notice = models.TextField(_("privacy notice"), blank=True, default="")
    terms = models.TextField(_("terms"), blank=True, default="")
    # A replaced logo stays on the disk (no hard deletes).
    logo = models.FileField(_("logo"), upload_to=logo_path, max_length=255, blank=True, default="")
    logo_type = models.CharField(_("logo file type"), max_length=100, blank=True, default="")

    history_hidden_fields = ("logo_type",)

    class Meta:
        verbose_name = _("online booking settings")
        verbose_name_plural = _("online booking settings")
        constraints = [
            models.UniqueConstraint(fields=["tenant"], name="online_settings_one_per_tenant"),
        ]

    def __str__(self) -> str:
        return str(self._meta.verbose_name)
