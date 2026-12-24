"""SMS and e-mail (step 5, DECISIONS.md "SMS / e-mail"): settings, templates and the message log.

``Message`` is both the outbox and the log (ADR 011); the outbox fields come with the reminders.
"""

import datetime as dt
import uuid
from decimal import Decimal
from typing import ClassVar

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from bookings.models import Booking
from clients.models import Client
from core.models import TenantScopedModel, User


class MessageKind(models.TextChoices):
    REMINDER = "reminder", _("Reminder")
    AFTER_VISIT = "after_visit", _("After the visit")
    MOVED = "moved", _("Moved visit")
    CANCELLED = "cancelled", _("Cancelled visit")
    CONFIRMATION = "confirmation", _("Confirmation")
    FREED_TIME = "freed_time", _("Freed time")
    MANUAL = "manual", _("Manual message")
    CAMPAIGN = "campaign", _("Promotion")
    RETURN_VISIT = "return_visit", _("Time for the next visit")


# The kinds the outbox creates by itself, at most once per visit and channel.
AUTOMATIC_KINDS = ("reminder", "after_visit", "return_visit")
# Invitations to buy: they need the marketing consent, keep the quiet hours, share the limit of
# days and let messages about visits go first.
PROMOTION_KINDS = (MessageKind.CAMPAIGN, MessageKind.RETURN_VISIT)

# Templates a manual message can start from: messages about a visit.
VISIT_TEMPLATE_KINDS = (
    MessageKind.REMINDER,
    MessageKind.AFTER_VISIT,
    MessageKind.MOVED,
    MessageKind.CANCELLED,
    MessageKind.CONFIRMATION,
    MessageKind.FREED_TIME,
)
VISIT_TEMPLATE_KIND_CHOICES = [(kind.value, kind.label) for kind in VISIT_TEMPLATE_KINDS]
# The kinds a salon writes a template for.
TEMPLATE_KIND_CHOICES = [
    (kind.value, kind.label) for kind in (*VISIT_TEMPLATE_KINDS, MessageKind.RETURN_VISIT)
]


class Channel(models.TextChoices):
    SMS = "sms", "SMS"
    EMAIL = "email", _("E-mail")


class ChannelChoice(models.TextChoices):
    """How a kind of message is sent."""

    SMS = "sms", "SMS"
    EMAIL = "email", _("E-mail")
    SMS_OR_EMAIL = "sms_or_email", _("SMS, or e-mail when SMS is not possible")


class ReminderTiming(models.TextChoices):
    HOURS_2 = "2h", _("2 hours before")
    HOURS_12 = "12h", _("12 hours before")
    HOURS_24 = "24h", _("24 hours before")
    HOURS_48 = "48h", _("48 hours before")
    DAY_BEFORE_18 = "day_before_18", _("The day before at 18:00")


class AfterVisitMode(models.TextChoices):
    OFF = "off", _("Off")
    AFTER_CHECKOUT = "after_checkout", _("Right after checkout")
    HOURS_AFTER = "hours_after", _("Some hours after the visit")


class MessagingSettings(TenantScopedModel):
    """The salon's message settings (SMS i e-mail > Ustawienia); a business has at most one row."""

    reminders_enabled = models.BooleanField(_("send reminders"), default=True)
    reminder_timing = models.CharField(
        _("reminder timing"),
        max_length=20,
        choices=ReminderTiming.choices,
        default=ReminderTiming.HOURS_24,
    )
    reminder_channel = models.CharField(
        _("reminder channel"),
        max_length=20,
        choices=ChannelChoice.choices,
        default=ChannelChoice.SMS_OR_EMAIL,
    )
    after_visit_mode = models.CharField(
        _("message after the visit"),
        max_length=20,
        choices=AfterVisitMode.choices,
        default=AfterVisitMode.HOURS_AFTER,
    )
    after_visit_hours = models.PositiveSmallIntegerField(
        _("hours after the visit"),
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(72)],
    )
    # 0 sends it after every visit.
    after_visit_min_days = models.PositiveSmallIntegerField(
        _("days between two messages after a visit to one client"),
        default=30,
        validators=[MaxValueValidator(365)],
    )
    after_visit_channel = models.CharField(
        _("channel of the message after the visit"),
        max_length=20,
        choices=ChannelChoice.choices,
        default=ChannelChoice.SMS,
    )
    moved_channel = models.CharField(
        _("channel of the moved-visit message"),
        max_length=20,
        choices=ChannelChoice.choices,
        default=ChannelChoice.SMS,
    )
    cancelled_channel = models.CharField(
        _("channel of the cancellation message"),
        max_length=20,
        choices=ChannelChoice.choices,
        default=ChannelChoice.SMS,
    )
    automatic_confirmations = models.BooleanField(
        _("confirm new visits automatically"), default=False
    )
    # 0 turns the limit off (DECISIONS.md "SMS campaigns").
    campaign_min_days = models.PositiveSmallIntegerField(
        _("days between two promotions to one client"),
        default=14,
        validators=[MaxValueValidator(365)],
    )
    # How long before her return date a client is on the list "Czas na wizytę".
    return_lead_days = models.PositiveSmallIntegerField(
        _("days before the next visit is due"),
        default=7,
        validators=[MaxValueValidator(28)],
    )
    # The SMS that invites her, so many days before and at this hour.
    return_enabled = models.BooleanField(_("invite clients to the next visit"), default=False)
    return_send_time = models.TimeField(_("invitation hour"), default=dt.time(11))
    quiet_hours_start = models.TimeField(_("quiet hours from"), default=dt.time(21))
    quiet_hours_end = models.TimeField(_("quiet hours until"), default=dt.time(8))
    strip_diacritics = models.BooleanField(_("send SMS without Polish letters"), default=True)
    # Empty until the sender name is registered with the provider: its test sender is used then.
    sms_sender = models.CharField(_("SMS sender name"), max_length=11, blank=True, default="")
    sms_part_price = models.DecimalField(
        _("price of one SMS part"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.16"),
        validators=[MinValueValidator(Decimal(0))],
    )
    salon_phone = models.CharField(_("salon phone"), max_length=30, blank=True, default="")
    salon_address = models.CharField(_("salon address"), max_length=200, blank=True, default="")
    review_link = models.CharField(_("Google review link"), max_length=200, blank=True, default="")
    # E-mails go from the server's address (DEFAULT_FROM_EMAIL, verified with Brevo) under the
    # salon's name; replies go to the salon.
    email_sender_name = models.CharField(
        _("e-mail sender name"), max_length=100, blank=True, default=""
    )
    email_reply_to = models.EmailField(_("reply-to address"), blank=True, default="")

    class Meta:
        verbose_name = _("message settings")
        verbose_name_plural = _("message settings")
        constraints = [
            models.UniqueConstraint(fields=["tenant"], name="messaging_settings_one_per_tenant"),
        ]

    def __str__(self) -> str:
        return str(self._meta.verbose_name)


class MessageTemplate(TenantScopedModel):
    """The text of one kind of message for one channel (SMS i e-mail > Szablony)."""

    kind = models.CharField(_("kind"), max_length=20, choices=TEMPLATE_KIND_CHOICES)
    channel = models.CharField(_("channel"), max_length=10, choices=Channel.choices)
    is_enabled = models.BooleanField(_("enabled"), default=True)
    # E-mail only.
    subject = models.CharField(_("subject"), max_length=200, blank=True, default="")
    text = models.TextField(_("text"))

    class Meta:
        verbose_name = _("message template")
        verbose_name_plural = _("message templates")
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "kind", "channel"], name="messaging_template_one_per_kind"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} ({self.get_channel_display()})"


class MessageStatus(models.TextChoices):
    SCHEDULED = "scheduled", pgettext_lazy("message status", "Scheduled")
    SENDING = "sending", pgettext_lazy("message status", "Sending")
    SENT = "sent", pgettext_lazy("message status", "Sent")
    DELIVERED = "delivered", pgettext_lazy("message status", "Delivered")
    FAILED = "failed", pgettext_lazy("message status", "Failed")
    SKIPPED = "skipped", pgettext_lazy("message status", "Skipped")
    CANCELLED = "cancelled", pgettext_lazy("message status", "Cancelled")


def new_idx() -> str:
    return uuid.uuid4().hex


class CampaignStatus(models.TextChoices):
    """What a person did with it. Whether a confirmed campaign waits, is being sent or was sent is
    worked out from its messages."""

    DRAFT = "draft", pgettext_lazy("campaign status", "Draft")
    CONFIRMED = "confirmed", pgettext_lazy("campaign status", "Confirmed")
    STOPPED = "stopped", pgettext_lazy("campaign status", "Stopped")


class AudienceMode(models.TextChoices):
    FILTERS = "filters", _("By filters")
    PICKED = "picked", _("Chosen clients")


class Campaign(TenantScopedModel):
    """One SMS to many clients (DECISIONS.md "SMS campaigns")."""

    name = models.CharField(_("name"), max_length=100)
    # Without the line about resigning, which the app adds (campaigns.campaign_text).
    text = models.TextField(_("text"), blank=True, default="")
    audience_mode = models.CharField(
        _("recipients"),
        max_length=10,
        choices=AudienceMode.choices,
        default=AudienceMode.FILTERS,
    )
    # The filters, as campaigns_api.AudienceSerializer validates them.
    audience = models.JSONField(_("filters"), blank=True, default=dict)
    picked_clients = models.ManyToManyField(
        Client, blank=True, related_name="+", verbose_name=_("chosen clients")
    )
    # Only for the filters: a client left out by hand.
    excluded_clients = models.ManyToManyField(
        Client, blank=True, related_name="+", verbose_name=_("clients left out")
    )
    # Empty: right after confirming.
    send_at = models.DateTimeField(_("send at"), null=True, blank=True)
    status = models.CharField(
        _("status"), max_length=20, choices=CampaignStatus.choices, default=CampaignStatus.DRAFT
    )
    confirmed_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("confirmed by"),
    )
    confirmed_at = models.DateTimeField(_("confirmed at"), null=True, blank=True)
    estimated_parts = models.PositiveIntegerField(_("estimated SMS parts"), null=True, blank=True)

    # Ids of services, people and tags say nothing to a reader.
    history_hidden_fields: ClassVar[tuple[str, ...]] = ("audience",)

    class Meta:
        verbose_name = _("promotion")
        verbose_name_plural = _("promotions")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return self.name


class Message(TenantScopedModel):
    """One SMS or e-mail: what was (or will be) sent, to whom, and what happened to it."""

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="messages", verbose_name=_("client")
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="messages",
        verbose_name=_("visit"),
    )
    campaign = models.ForeignKey(
        Campaign,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="messages",
        verbose_name=_("promotion"),
    )
    kind = models.CharField(_("kind"), max_length=20, choices=MessageKind.choices)
    channel = models.CharField(_("channel"), max_length=10, choices=Channel.choices)
    status = models.CharField(
        _("status"), max_length=20, choices=MessageStatus.choices, default=MessageStatus.SCHEDULED
    )
    # A phone number (E.164) or an e-mail address; empty for a skipped message.
    recipient = models.CharField(_("recipient"), max_length=254, blank=True, default="")
    subject = models.CharField(_("subject"), max_length=200, blank=True, default="")
    text = models.TextField(_("text"), blank=True, default="")
    # Sent to SMSAPI and returned in its delivery reports: letters and digits only.
    idx = models.CharField(_("message key"), max_length=32, unique=True, default=new_idx)
    provider_id = models.CharField(
        _("provider's message id"), max_length=32, blank=True, default=""
    )
    parts = models.PositiveSmallIntegerField(_("SMS parts"), null=True, blank=True)
    # What the provider charged, in its points (PLN for SMSAPI).
    cost = models.DecimalField(_("cost"), max_digits=8, decimal_places=4, null=True, blank=True)
    # Why a message was skipped, or the provider's error.
    error = models.CharField(_("reason"), max_length=500, blank=True, default="")
    # When the outbox sends it; a retry moves it later.
    due_at = models.DateTimeField(_("due at"), default=timezone.now)
    attempts = models.PositiveSmallIntegerField(_("attempts"), default=0)
    # The start of the visit the text was written for: a moved visit makes the text wrong.
    visit_starts_at = models.DateTimeField(_("visit start"), null=True, blank=True)
    sent_at = models.DateTimeField(_("sent at"), null=True, blank=True)
    delivered_at = models.DateTimeField(_("delivered at"), null=True, blank=True)
    # A manual message sent without the client's consent, confirmed by someone with
    # manage_messaging (DECISIONS.md "SMS / e-mail").
    consent_overridden = models.BooleanField(_("sent without consent"), default=False)
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("sent by"),
    )

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("idx", "attempts")

    class Meta:
        verbose_name = _("message")
        verbose_name_plural = _("messages")
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["tenant", "created_at"]),
            models.Index(
                fields=["due_at"],
                condition=Q(status="scheduled"),
                name="messaging_message_due",
            ),
        ]
        constraints = [
            # ADR 011: one automatic message of a kind per visit and channel; a cancelled one
            # (e.g. for the old time of a moved visit) makes room for a new one.
            models.UniqueConstraint(
                fields=["booking", "kind", "channel"],
                condition=Q(kind__in=AUTOMATIC_KINDS) & ~Q(status="cancelled"),
                name="messaging_one_automatic_message_per_visit",
            ),
            # A second click or a repeated request cannot send a campaign twice.
            models.UniqueConstraint(
                fields=["campaign", "client"], name="messaging_one_campaign_message_per_client"
            ),
            models.UniqueConstraint(
                fields=["campaign", "recipient"],
                condition=~Q(recipient=""),
                name="messaging_one_campaign_message_per_phone",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} → {self.recipient or '—'}"
