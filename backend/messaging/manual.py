"""Manual messages from a visit, a client card or the waitlist (DECISIONS.md "SMS / e-mail").

A manual message is a row in the outbox like any other, sent right away in the request so the
person sees at once whether it went. It needs the client's notification consent for the channel,
unless someone with ``manage_messaging`` confirms sending without it.
"""

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from bookings.models import Booking, ContactResult, WaitlistContact, WaitlistEntry
from bookings.visits import check_may_change
from bookings.waitlist import lock_waiting, uses_waitlist
from clients.models import Client
from core.models import Membership, Perm
from staff.models import StaffMember

from .models import Channel, Message, MessageKind, MessageStatus, MessagingSettings
from .outbox import fill_text, send_message
from .providers import get_sms_provider
from .recipients import Recipient, Skip, recipient_for
from .rendering import (
    date_text,
    empty_variables,
    empty_variables_text,
    render,
    salon_values,
    time_text,
    visit_values,
)
from .sms_text import SmsCount, count_sms, sms_text
from .templates import messaging_settings, template_for


@dataclass(frozen=True)
class Offer:
    """The freed time a waiting client is told about (WL-4). It is not held for her."""

    entry: WaitlistEntry
    staff_member: StaffMember
    starts_at: dt.datetime


@dataclass(frozen=True)
class Draft:
    """A manual message as the person writes it."""

    client: Client
    booking: Booking | None
    channel: str
    subject: str
    text: str
    ignore_consent: bool = False
    offer: Offer | None = None


def check_may_send(
    membership: Membership, booking: Booking | None, offer: Offer | None = None
) -> None:
    """About a visit: whoever can change it. About a freed time: whoever uses the waitlist.
    About a client: whoever manages clients or messages."""
    if offer is not None:
        if not uses_waitlist(membership):
            raise PermissionDenied(_("You cannot send messages to clients."))
        return
    if booking is not None:
        people = booking.items.values_list("staff_member_id", flat=True)
        # A message changes nothing of the visit, so its time does not matter here.
        check_may_change(membership, people, [])
        return
    if not (membership.has_perm(Perm.MANAGE_CLIENTS) or membership.has_perm(Perm.MANAGE_MESSAGING)):
        raise PermissionDenied(_("You cannot send messages to clients."))


def values_for(
    client: Client,
    booking: Booking | None,
    settings: MessagingSettings,
    offer: Offer | None = None,
) -> dict[str, str]:
    """The variables: a visit's, an offered time's, or a client's own (the visit variables stay
    empty)."""
    if booking is not None:
        return visit_values(booking, settings)
    own = {**salon_values(client.tenant, settings), "imie": client.first_name}
    if offer is not None:
        start = offer.starts_at.astimezone(ZoneInfo(client.tenant.time_zone))
        return {
            **own,
            "data": date_text(start.date()),
            "godzina": time_text(start),
            "usluga": offer.entry.service.name,
            "pracownica": offer.staff_member.first_name,
        }
    return {
        **own,
        "data": "",
        "godzina": "",
        "usluga": "",
        "pracownica": "",
        "link_wizyty": "",
    }


def template_text(
    client: Client,
    booking: Booking | None,
    kind: str,
    channel: str,
    offer: Offer | None = None,
) -> tuple[str, str]:
    """A template filled in for this client, visit or offered time: (subject, text).
    A variable without a value stays in the text, so the person sees what to type and where."""
    settings = messaging_settings(client.tenant)
    template = template_for(client.tenant, kind, channel)
    values = {
        name: value or f"{{{name}}}"
        for name, value in values_for(client, booking, settings, offer).items()
    }
    return render(template.subject, values), render(template.text, values)


@dataclass(frozen=True)
class Preview:
    text: str  # what goes out: variables filled in, Polish letters replaced in an SMS
    sms: SmsCount | None
    to: str  # the phone or e-mail; empty when there is none
    problem: str  # why it cannot go as it is; empty when it can
    consent_missing: bool  # the problem is only the consent, which manage_messaging may skip
    empty_variables: list[str]  # variables in the text without a value: it cannot go with them


def draft_texts(draft: Draft) -> tuple[str, ...]:
    """What goes out of a draft: only an e-mail has a subject."""
    return (draft.text,) if draft.channel == Channel.SMS else (draft.subject, draft.text)


def preview(draft: Draft) -> Preview:
    settings = messaging_settings(draft.client.tenant)
    values = values_for(draft.client, draft.booking, settings, draft.offer)
    rendered = render(draft.text, values)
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
        empty_variables=empty_variables(values, *draft_texts(draft)),
    )


def send(membership: Membership, draft: Draft, now: dt.datetime | None = None) -> Message:
    """Writes the message and sends it at once; a provider error leaves it for the retries."""
    check_may_send(membership, draft.booking, draft.offer)
    if draft.ignore_consent and not membership.has_perm(Perm.MANAGE_MESSAGING):
        raise PermissionDenied(_("Only people who manage messages can send without consent."))
    if not draft.text.strip():
        raise ValidationError({"text": [_("Write the message.")]})
    recipient = recipient_for(draft.client, draft.channel, ignore_consent=draft.ignore_consent)
    if isinstance(recipient, Skip):
        raise ValidationError({"detail": recipient.reason})
    now = now or timezone.now()
    if draft.offer is not None and draft.offer.starts_at <= now:
        raise ValidationError({"offer": [_("This time has already passed.")]})
    settings = messaging_settings(draft.client.tenant)
    values = values_for(draft.client, draft.booking, settings, draft.offer)
    if empty := empty_variables(values, *draft_texts(draft)):
        raise ValidationError({"text": [empty_variables_text(empty)]})
    with transaction.atomic():
        entry = lock_waiting(draft.offer.entry, "offer") if draft.offer else None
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
        if draft.offer is not None and entry is not None:
            WaitlistContact.objects.create(
                tenant=draft.client.tenant,
                entry=entry,
                result=ContactResult.OFFERED,
                starts_at=draft.offer.starts_at,
                staff_member=draft.offer.staff_member,
                message=message,
                created_by=membership.user,
            )
    send_message(message, get_sms_provider(), now)
    return message
