"""The SMS that invites a client to her next visit (DECISIONS.md "Time for the next visit").

It is an invitation to buy, so it follows the rules of campaigns: the marketing consent, the last
line about resigning and the shared limit of days. A visit has at most one.
"""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass
from math import ceil
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, QuerySet, TextChoices, prefetch_related_objects
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from bookings.models import Booking
from bookings.returns import DueClient, DueService, due_clients, not_due_reason
from clients.models import Client, ConsentPurpose
from core.models import Tenant, User

from .campaign_results import WAITING, WENT, booked_after
from .campaigns import campaign_text, recent_promotions
from .models import Channel, Message, MessageKind, MessageStatus, MessagingSettings
from .outbox import after_quiet_hours, fill_text, send_message
from .providers import get_sms_provider
from .recipients import Skip, has_consent, recipient_for
from .rendering import empty_variables, empty_variables_text, render, salon_values
from .sms_text import SmsCount, count_sms, sms_text
from .templates import messaging_settings, template_for

# Later it is not created any more, so switching it on sends no wave of old invitations.
CREATE_WITHIN = dt.timedelta(days=3)
RESULTS_OF = dt.timedelta(days=30)


# --- When and what -------------------------------------------------------------------------------


def planned_time(due: DueService, settings: MessagingSettings, zone: ZoneInfo) -> dt.datetime:
    """So many days before the date, but never earlier than halfway from the visit to it."""
    halfway = due.visit_day + dt.timedelta(days=ceil((due.day - due.visit_day).days / 2))
    day = max(due.day - dt.timedelta(days=settings.return_lead_days), halfway)
    return dt.datetime.combine(day, settings.return_send_time, tzinfo=zone)


def return_values(due: DueService, settings: MessagingSettings) -> dict[str, str]:
    client = due.item.booking.client
    return {
        **salon_values(client.tenant, settings),
        "imie": client.first_name,
        "usluga": due.item.service.name,
    }


def return_messages(visits: Collection[int]) -> QuerySet[Message]:
    """The invitations of these visits; a cancelled one does not count, as in the constraint."""
    return Message.objects.filter(booking__in=visits, kind=MessageKind.RETURN_VISIT).exclude(
        status=MessageStatus.CANCELLED
    )


# --- Created by the outbox -----------------------------------------------------------------------


def create_due_return_messages(now: dt.datetime | None = None) -> int:
    """Creates the invitations whose time has come; returns how many."""
    now = now or timezone.now()
    switched_on = MessagingSettings.objects.filter(return_enabled=True, tenant__is_active=True)
    return sum(
        _create_for(settings.tenant, now) for settings in switched_on.select_related("tenant")
    )


def _create_for(tenant: Tenant, now: dt.datetime) -> int:
    with transaction.atomic():
        # Confirming a campaign takes the same lock: neither misses that the other one goes to
        # the same client, and two runs of the outbox do not create the same message.
        settings = MessagingSettings.objects.select_for_update().get(tenant=tenant)
        zone = ZoneInfo(tenant.time_zone)
        ready = [
            service
            for due in due_clients(tenant, now)
            if (service := _ready_service(due, settings, zone, now)) is not None
        ]
        template = template_for(tenant, MessageKind.RETURN_VISIT, Channel.SMS)
        text = campaign_text(template.text)
        if (
            not ready
            or not template.is_enabled
            or empty_variables(salon_values(tenant, settings), text)
        ):
            return 0
        prefetch_related_objects([due.item.booking.client for due in ready], "consents")
        recent = recent_promotions(tenant, now, settings.campaign_min_days)
        used = set(
            return_messages([due.item.booking_id for due in ready]).values_list(
                "booking", flat=True
            )
        )
        created = 0
        for due in ready:
            booking = due.item.booking
            recipient = recipient_for(booking.client, Channel.SMS, purpose=ConsentPurpose.MARKETING)
            # Not logged as skipped: the list shows why she does not get it.
            if isinstance(recipient, Skip) or booking.client_id in recent or booking.pk in used:
                continue
            message = _new_message(booking, after_quiet_hours(now, settings, zone))
            message.recipient = recipient.address
            fill_text(message, "", text, return_values(due, settings), settings)
            message.save()
            created += 1
        return created


def _ready_service(
    due: DueClient, settings: MessagingSettings, zone: ZoneInfo, now: dt.datetime
) -> DueService | None:
    """The service due first of those whose time has come and is not long past."""
    for service in due.services:
        if (
            planned_time(service, settings, zone)
            <= now
            < (planned_time(service, settings, zone) + CREATE_WITHIN)
        ):
            return service
    return None


def _new_message(booking: Booking, due_at: dt.datetime) -> Message:
    return Message(
        tenant=booking.tenant,
        client=booking.client,
        booking=booking,
        kind=MessageKind.RETURN_VISIT,
        channel=Channel.SMS,
        due_at=due_at,
    )


def problem_before_sending(message: Message, now: dt.datetime) -> tuple[str, str] | None:
    """Why the invitation must not go now: (status, reason). The outbox checks the consent."""
    by_hand = message.created_by_id is not None
    if not by_hand and not messaging_settings(message.tenant).return_enabled:
        return MessageStatus.CANCELLED, gettext("Invitations to the next visit are turned off.")
    assert message.booking is not None
    reason = not_due_reason(message.booking, now)
    return (MessageStatus.SKIPPED, reason) if reason else None


# --- On the list ---------------------------------------------------------------------------------


class ReturnSmsState(TextChoices):
    AVAILABLE = "available", _("Can be sent")
    PLANNED = "planned", _("Will be sent automatically")
    SCHEDULED = "scheduled", _("Waiting to be sent")
    SENT = "sent", _("Was sent")
    NO_CONSENT = "no_consent", _("No marketing consent")
    NO_PHONE = "no_phone", _("No phone number")
    RECENT_CAMPAIGN = "recent_campaign", _("Had a promotion recently")


@dataclass(frozen=True)
class ReturnSms:
    state: ReturnSmsState
    # When this SMS, or the promotion, went or will go.
    at: dt.datetime | None = None


def sms_states(
    tenant: Tenant, found: Collection[DueClient], now: dt.datetime
) -> dict[int, ReturnSms]:
    """What the list says about the SMS of each client, by her id; the clients need prefetched
    consents."""
    settings = messaging_settings(tenant)
    recent = recent_promotions(tenant, now, settings.campaign_min_days)
    visits = [service.item.booking_id for due in found for service in due.services]
    messages: dict[int, Message] = {}
    # The latest one wins.
    for message in return_messages(visits).filter(status__in=WAITING + WENT).order_by("pk"):
        assert message.booking_id is not None
        messages[message.booking_id] = message
    template = template_for(tenant, MessageKind.RETURN_VISIT, Channel.SMS)
    salon = salon_values(tenant, settings)
    automatic = (
        settings.return_enabled
        and template.is_enabled
        and not empty_variables(salon, campaign_text(template.text))
    )
    zone = ZoneInfo(tenant.time_zone)
    states = {}
    for due in found:
        own = [
            messages[service.item.booking_id]
            for service in due.services
            if service.item.booking_id in messages
        ]
        planned = planned_time(due.services[0], settings, zone) if automatic else None
        states[due.client.pk] = _state(due.client, own, recent.get(due.client.pk), planned, now)
    return states


def _state(
    client: Client,
    own: Collection[Message],
    promotion_at: dt.datetime | None,
    planned: dt.datetime | None,
    now: dt.datetime,
) -> ReturnSms:
    if own:
        last = max(own, key=lambda message: message.pk)
        if last.status in WAITING:
            return ReturnSms(ReturnSmsState.SCHEDULED, last.due_at)
        return ReturnSms(ReturnSmsState.SENT, last.sent_at)
    if isinstance(recipient_for(client, Channel.SMS, purpose=ConsentPurpose.MARKETING), Skip):
        agreed = has_consent(client, Channel.SMS, ConsentPurpose.MARKETING)
        return ReturnSms(ReturnSmsState.NO_PHONE if agreed else ReturnSmsState.NO_CONSENT)
    if promotion_at is not None:
        return ReturnSms(ReturnSmsState.RECENT_CAMPAIGN, promotion_at)
    if planned is not None and planned > now:
        return ReturnSms(ReturnSmsState.PLANNED, planned)
    return ReturnSms(ReturnSmsState.AVAILABLE)


@dataclass(frozen=True)
class Results:
    sent: int
    # Clients, not visits: she may book two.
    booked: int


def results(tenant: Tenant, now: dt.datetime) -> Results:
    """What came of the invitations of the last 30 days."""
    went = Message.objects.for_tenant(tenant).filter(
        kind=MessageKind.RETURN_VISIT, status__in=WENT, sent_at__gte=now - RESULTS_OF
    )
    booked = went.filter(booked_after()).aggregate(clients=Count("client", distinct=True))
    return Results(sent=went.count(), booked=booked["clients"])


# --- By hand -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReturnPreview:
    text: str
    sms: SmsCount
    to: str
    problem: str  # why it cannot go; empty when it can
    recent_promotion_at: dt.datetime | None  # only a warning
    goes_at: dt.datetime | None  # in the quiet hours: when they end


def preview_return_sms(client: Client, now: dt.datetime) -> ReturnPreview:
    settings = messaging_settings(client.tenant)
    due = _due_service(client, now)
    text = campaign_text(template_for(client.tenant, MessageKind.RETURN_VISIT, Channel.SMS).text)
    sent = sms_text(render(text, return_values(due, settings)), settings.strip_diacritics)
    recipient = recipient_for(client, Channel.SMS, purpose=ConsentPurpose.MARKETING)
    recent = recent_promotions(client.tenant, now, settings.campaign_min_days)
    allowed = after_quiet_hours(now, settings, ZoneInfo(client.tenant.time_zone))
    return ReturnPreview(
        text=sent,
        sms=count_sms(sent),
        to="" if isinstance(recipient, Skip) else recipient.address,
        problem=_problem(client, settings),
        recent_promotion_at=recent.get(client.pk),
        goes_at=allowed if allowed != now else None,
    )


def send_return_sms(client: Client, user: User, now: dt.datetime | None = None) -> Message:
    """Sends the invitation now, or after the quiet hours. The limit of days only warns."""
    now = now or timezone.now()
    tenant = client.tenant
    with transaction.atomic():
        settings = MessagingSettings.objects.select_for_update().get(
            pk=messaging_settings(tenant).pk
        )
        due = _due_service(client, now)
        if problem := _problem(client, settings):
            raise ValidationError({"detail": problem})
        # One that was skipped or failed never reached her, so its row goes again.
        message = return_messages([due.item.booking_id]).first() or _new_message(
            due.item.booking, now
        )
        message.status, message.error = MessageStatus.SENDING, ""
        message.due_at, message.attempts = now, 0
        message.recipient = client.phone
        message.created_by = user
        text = campaign_text(template_for(tenant, MessageKind.RETURN_VISIT, Channel.SMS).text)
        fill_text(message, "", text, return_values(due, settings), settings)
        message.save()
    send_message(message, get_sms_provider(), now)
    return message


def _due_service(client: Client, now: dt.datetime) -> DueService:
    """The service the invitation is about: the one due first."""
    found = due_clients(client.tenant, now, clients=[client.pk])
    if not found:
        raise ValidationError({"detail": gettext("This client is not on the list any more.")})
    [due] = found
    visits = [service.item.booking_id for service in due.services]
    if return_messages(visits).filter(status__in=WAITING + WENT).exists():
        raise ValidationError({"detail": gettext("This client already got this SMS.")})
    return due.services[0]


def _problem(client: Client, settings: MessagingSettings) -> str:
    template = template_for(client.tenant, MessageKind.RETURN_VISIT, Channel.SMS)
    if not template.is_enabled:
        return gettext("The template of this SMS is turned off.")
    if empty := empty_variables(
        salon_values(client.tenant, settings), campaign_text(template.text)
    ):
        return empty_variables_text(empty)
    recipient = recipient_for(client, Channel.SMS, purpose=ConsentPurpose.MARKETING)
    return recipient.reason if isinstance(recipient, Skip) else ""
