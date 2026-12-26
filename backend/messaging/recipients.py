"""Who a message can go to (DECISIONS.md "SMS / e-mail" and "SMS campaigns").

It needs the client's consent for the channel (to notifications for a message about a visit, to
marketing for a campaign) and a usable phone or e-mail; otherwise the message is logged as skipped
with the reason.
"""

from dataclasses import dataclass

from django.utils.translation import gettext as _

from bookings.models import Booking, BookingSource
from clients.models import Client, ConsentPurpose
from clients.text import PLACEHOLDER_PHONE

from .models import Channel, MessageKind


@dataclass(frozen=True)
class Recipient:
    address: str


@dataclass(frozen=True)
class Skip:
    reason: str


def has_consent(client: Client, channel: str, purpose: str) -> bool:
    return any(
        consent.channel == channel and consent.purpose == purpose and consent.granted
        for consent in client.current_consents
    )


def has_refused(client: Client, channel: str, purpose: str) -> bool:
    """Said no, which is more than never having been asked."""
    return any(
        consent.channel == channel
        and consent.purpose == purpose
        and consent.pk is not None
        and not consent.granted
        for consent in client.current_consents
    )


def consent_implied(booking: Booking | None, kind: str) -> bool:
    """Whoever books online is told on the page that these two messages will come, so only an
    earlier refusal stops them."""
    return (
        booking is not None
        and booking.source == BookingSource.ONLINE
        and kind in (MessageKind.CONFIRMATION, MessageKind.REMINDER)
    )


def no_consent_reason(channel: str, purpose: str) -> str:
    if purpose == ConsentPurpose.MARKETING:
        return _("No consent to marketing.")
    if channel == Channel.SMS:
        return _("No consent to SMS notifications.")
    return _("No consent to e-mail notifications.")


def recipient_for(
    client: Client,
    channel: str,
    *,
    purpose: str = ConsentPurpose.NOTIFICATIONS,
    ignore_consent: bool = False,
    implied: bool = False,
) -> Recipient | Skip:
    """The client's phone or e-mail for the channel, or why the message cannot go.

    ``ignore_consent`` is for a manual message that someone with ``manage_messaging`` confirmed.
    Marketing without consent is against the law, so nobody can skip that one. ``implied``: see
    ``consent_implied``.
    """
    if ignore_consent and purpose == ConsentPurpose.MARKETING:
        raise ValueError("The marketing consent cannot be skipped.")
    allowed = has_consent(client, channel, purpose) or (
        implied and not has_refused(client, channel, purpose)
    )
    if not ignore_consent and not allowed:
        return Skip(no_consent_reason(channel, purpose))
    if channel == Channel.SMS:
        # Imported clients may still have Beautymanago's placeholder for "no phone".
        if not client.phone or client.phone == PLACEHOLDER_PHONE:
            return Skip(_("No phone number."))
        return Recipient(client.phone)
    if not client.email:
        return Skip(_("No e-mail address."))
    return Recipient(client.email)
