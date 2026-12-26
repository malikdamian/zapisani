"""Online booking (DECISIONS.md, "Online booking"; ADR 016 and 017)."""

import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from bookings.models import Booking
from clients.models import Client
from core.models import Tenant, TenantScopedModel, TimeStampedModel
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


class PhoneCheck(TimeStampedModel):
    """An SMS code sent to prove a phone number (ADR 017). Deleted after 30 days, so it has no
    change history."""

    # Part of the address that confirms the code, so it must not be guessable.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant, on_delete=models.PROTECT, related_name="+", verbose_name=_("tenant")
    )
    phone = models.CharField(_("phone"), max_length=16)
    code_hash = models.CharField(_("code"), max_length=64)
    tries = models.PositiveSmallIntegerField(_("tries"), default=0)
    expires_at = models.DateTimeField(_("expires at"))
    confirmed_at = models.DateTimeField(_("confirmed at"), null=True, blank=True)

    class Meta:
        verbose_name = _("phone check")
        verbose_name_plural = _("phone checks")
        indexes = [
            models.Index(fields=["tenant", "created_at"]),
            models.Index(fields=["phone", "created_at"]),
        ]

    def __str__(self) -> str:
        return str(self.pk)


class OnlineRequest(TimeStampedModel):
    """The key the page sends with a booking, so a double tap or a lost answer returns the same
    visit. Deleted after 30 days, so it has no change history."""

    tenant = models.ForeignKey(
        Tenant, on_delete=models.PROTECT, related_name="+", verbose_name=_("tenant")
    )
    key = models.UUIDField(_("key"))
    booking = models.ForeignKey(
        Booking, on_delete=models.PROTECT, related_name="+", verbose_name=_("visit")
    )

    class Meta:
        verbose_name = _("online booking request")
        verbose_name_plural = _("online booking requests")
        constraints = [
            models.UniqueConstraint(fields=["tenant", "key"], name="online_request_unique_key"),
        ]

    def __str__(self) -> str:
        return str(self.key)


class RememberedPhone(TimeStampedModel):
    """A browser that proved a phone number, for one salon (ADR 017). "Wyloguj" deletes the row,
    so it has no change history."""

    tenant = models.ForeignKey(
        Tenant, on_delete=models.PROTECT, related_name="+", verbose_name=_("tenant")
    )
    # SHA-256 of the random token in the cookie; the token itself is not stored.
    token_hash = models.CharField(_("token"), max_length=64, unique=True)
    phone = models.CharField(_("phone"), max_length=16)
    # Known after the first booking: the card her visits go to.
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="remembered_phones",
        verbose_name=_("client"),
    )
    # Without "Zapamiętaj mnie" the proof ends with the browser session.
    is_remembered = models.BooleanField(_("remembered"), default=False)
    last_used_at = models.DateTimeField(_("last used at"))
    expires_at = models.DateTimeField(_("expires at"))

    class Meta:
        verbose_name = _("remembered phone")
        verbose_name_plural = _("remembered phones")

    def __str__(self) -> str:
        return str(self.pk)
