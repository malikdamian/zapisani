"""Manual messages from a visit or a client card (DECISIONS.md "SMS / e-mail", MSG-5).

A manual message is a row in the outbox like any other, sent right away in the request so the
person sees at once whether it went. It needs the client's notification consent for the channel,
unless someone with ``manage_messaging`` confirms sending without it.
"""

import datetime as dt
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from bookings.models import Booking
from bookings.visits import check_may_change
from clients.models import Client
from core.models import Membership, Perm

from .models import Channel, Message, MessageKind, MessageStatus, MessagingSettings
from .outbox import fill_text, send_message
from .providers import get_sms_provider
from .recipients import Recipient, Skip, recipient_for
from .rendering import render, salon_values, visit_values
from .sms_text import SmsCount, count_sms, sms_text
from .templates import messaging_settings, template_for


@dataclass(frozen=True)
class Draft:
    """A manual message as the person writes it."""

    client: Client
    booking: Booking | None
    channel: str
    subject: str
    text: str
    ignore_consent: bool = False


def check_may_send(membership: Membership, client: Client, booking: Booking | None) -> None:
    """About a visit: whoever can change it. About a client: whoever manages clients or
    messages."""
    if booking is not None:
        people = booking.items.values_list("staff_member_id", flat=True)
        # A message changes nothing of the visit, so its time does not matter here.
        check_may_change(membership, people, [])
        return
    if not (membership.has_perm(Perm.MANAGE_CLIENTS) or membership.has_perm(Perm.MANAGE_MESSAGING)):
        raise PermissionDenied(_("You cannot send messages to clients."))


def values_for(
    client: Client, booking: Booking | None, settings: MessagingSettings
) -> dict[str, str]:
    """The variables: a visit's, or a client's own (the visit variables stay empty)."""
    if booking is not None:
        return visit_values(booking, settings)
    return {
        **salon_values(client.tenant, settings),
        "imie": client.first_name,
        "data": "",
        "godzina": "",
        "usluga": "",
        "pracownica": "",
    }


def template_text(
    client: Client, booking: Booking | None, kind: str, channel: str
) -> tuple[str, str]:
    """A template filled in for this client or visit: (subject, text)."""
    settings = messaging_settings(client.tenant)
    template = template_for(client.tenant, kind, channel)
    values = values_for(client, booking, settings)
    return render(template.subject, values), render(template.text, values)


@dataclass(frozen=True)
class Preview:
    text: str  # what goes out: variables filled in, Polish letters replaced in an SMS
    sms: SmsCount | None
    to: str  # the phone or e-mail; empty when there is none
    problem: str  # why it cannot go as it is; empty when it can
    consent_missing: bool  # the problem is only the consent, which manage_messaging may skip


def preview(draft: Draft) -> Preview:
    settings = messaging_settings(draft.client.tenant)
    rendered = render(draft.text, values_for(draft.client, draft.booking, settings))
    sms = None
    if draft.channel == Channel.SMS:
        rendered = sms_text(rendered, settings.strip_diacritics)
        sms = count_sms(rendered)
    with_consent = recipient_for(draft.client, draft.channel)
    without = recipient_for(draft.client, draft.channel, ignore_consent=True)
    return Preview(
        text=rendered,
        sms=sms,
        to=without.address if isinstance(without, Recipient) else "",
        problem=with_consent.reason if isinstance(with_consent, Skip) else "",
        consent_missing=isinstance(with_consent, Skip) and isinstance(without, Recipient),
    )


def send(membership: Membership, draft: Draft, now: dt.datetime | None = None) -> Message:
    """Writes the message and sends it at once; a provider error leaves it for the retries."""
    check_may_send(membership, draft.client, draft.booking)
    if draft.ignore_consent and not membership.has_perm(Perm.MANAGE_MESSAGING):
        raise PermissionDenied(_("Only people who manage messages can send without consent."))
    if not draft.text.strip():
        raise ValidationError({"text": [_("Write the message.")]})
    recipient = recipient_for(draft.client, draft.channel, ignore_consent=draft.ignore_consent)
    if isinstance(recipient, Skip):
        raise ValidationError({"detail": recipient.reason})
    now = now or timezone.now()
    settings = messaging_settings(draft.client.tenant)
    values = values_for(draft.client, draft.booking, settings)
    with transaction.atomic():
        message = Message(
            tenant=draft.client.tenant,
            client=draft.client,
            booking=draft.booking,
            kind=MessageKind.MANUAL,
            channel=draft.channel,
            # Taken by this request; a row left "sending" goes back to the queue (ADR 011).
            status=MessageStatus.SENDING,
            recipient=recipient.address,
            due_at=now,
            consent_overridden=draft.ignore_consent,
            created_by=membership.user,
        )
        # An e-mail needs a subject; the salon's name is better than none.
        subject = draft.subject.strip() or draft.client.tenant.name
        fill_text(message, subject, draft.text, values, settings)
        message.save()
    send_message(message, get_sms_provider(), now)
    return message
