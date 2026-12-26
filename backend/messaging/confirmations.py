"""The confirmation of a visit booked online (DECISIONS.md, "Online booking")."""

from django.db import transaction
from django.utils import timezone

from bookings.models import Booking
from core.models import Tenant

from .models import Channel, Message, MessageKind, MessageStatus
from .outbox import Text, choose_text, visit_start, write_message
from .rendering import empty_variables, salon_values
from .tasks import send_message_now
from .templates import messaging_settings, template_for

VISIT_LINK = "{link_wizyty}"


def with_visit_link(text: str) -> str:
    """The salon's text, always with the link: only there can the client cancel by herself."""
    return text if VISIT_LINK in text else f"{text.rstrip()}\nOdwołanie: {VISIT_LINK}"


def confirm_online_visit(booking: Booking) -> Message | None:
    """Writes the SMS in the transaction of the booking and sends it right after, also in quiet
    hours: the client is waiting for it. If that fails, the outbox sends it."""
    template = template_for(booking.tenant, MessageKind.CONFIRMATION, Channel.SMS)
    start = visit_start(booking)
    if not template.is_enabled or start is None:
        return None
    text = Text(Channel.SMS, "", with_visit_link(template.text))
    choice = choose_text(booking, [text], MessageKind.CONFIRMATION)
    settings = messaging_settings(booking.tenant)
    message = write_message(
        booking, MessageKind.CONFIRMATION, choice, timezone.now(), start, settings, text
    )
    if message is not None and message.status == MessageStatus.SCHEDULED:
        pk = message.pk
        # Robust: the visit is saved, so a queue that does not answer must not look like an error.
        transaction.on_commit(lambda: send_message_now.delay(pk), robust=True)
    return message


def missing_in_confirmation(tenant: Tenant) -> list[str]:
    """The salon data without which no confirmation can go."""
    template = template_for(tenant, MessageKind.CONFIRMATION, Channel.SMS)
    if not template.is_enabled:
        return []
    return empty_variables(salon_values(tenant, messaging_settings(tenant)), template.text)
