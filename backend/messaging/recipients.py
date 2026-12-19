"""Who a message about a visit can go to (DECISIONS.md "SMS / e-mail").

It needs the client's notification consent for the channel and a usable phone or e-mail;
otherwise the message is logged as skipped with the reason.
"""

from dataclasses import dataclass

from django.utils.translation import gettext as _

from clients.models import Client, ConsentPurpose
from clients.text import PLACEHOLDER_PHONE

from .models import Channel


@dataclass(frozen=True)
class Recipient:
    address: str


@dataclass(frozen=True)
class Skip:
    reason: str


def has_notification_consent(client: Client, channel: str) -> bool:
    return any(
        consent.channel == channel
        and consent.purpose == ConsentPurpose.NOTIFICATIONS
        and consent.granted
        for consent in client.current_consents
    )


def recipient_for(
    client: Client, channel: str, *, ignore_consent: bool = False
) -> Recipient | Skip:
    """The client's phone or e-mail for the channel, or why the message cannot go.

    ``ignore_consent`` is for a manual message that someone with ``manage_messaging`` confirmed.
    """
    if not ignore_consent and not has_notification_consent(client, channel):
        if channel == Channel.SMS:
            return Skip(_("No consent to SMS notifications."))
        return Skip(_("No consent to e-mail notifications."))
    if channel == Channel.SMS:
        # Imported clients may still have Beautymanago's placeholder for "no phone".
        if not client.phone or client.phone == PLACEHOLDER_PHONE:
            return Skip(_("No phone number."))
        return Recipient(client.phone)
    if not client.email:
        return Skip(_("No e-mail address."))
    return Recipient(client.email)
