"""Messages when the salon moves or cancels a visit (DECISIONS.md "SMS / e-mail", MSG-5).

Both are written in the transaction of the change (ADR 011), so a change that is rolled back
leaves no message behind.

- Moved: only when a reminder for the old time already went (otherwise the new time gets its own
  reminder), 2 minutes after the last change: moving the visit back in that time sends nothing.
- Cancelled by the salon: when "Powiadom klientkę" is ticked. Cancellations by the client send
  nothing.
"""

import datetime as dt
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from bookings.models import Booking
from core.models import User

from .care_visits import cancel_moved_care
from .models import Message, MessageKind, MessageStatus
from .outbox import after_quiet_hours, cancel_all, choose_channel, create_message, visit_start
from .templates import messaging_settings

MOVED_DELAY = dt.timedelta(minutes=2)
WENT = (MessageStatus.SENDING, MessageStatus.SENT, MessageStatus.DELIVERED)


def soon(due: dt.datetime, start: dt.datetime, booking: Booking) -> dt.datetime:
    """``due``, moved out of the quiet hours unless that would be after the visit starts."""
    settings = messaging_settings(booking.tenant)
    later = after_quiet_hours(due, settings, ZoneInfo(booking.tenant.time_zone))
    return later if later < start else due


def _write(
    booking: Booking, kind: str, rule: str, due: dt.datetime, start: dt.datetime, user: User | None
) -> Message | None:
    choice = choose_channel(booking, kind, rule)
    if choice is None:
        return None
    message = create_message(booking, kind, choice, due, start, messaging_settings(booking.tenant))
    if message is not None and user is not None:
        message.created_by = user
        message.save()
    return message


def waiting_moves(booking: Booking) -> QuerySet[Message]:
    return Message.objects.filter(
        booking=booking, kind=MessageKind.MOVED, status=MessageStatus.SCHEDULED
    )


def after_move(booking: Booking, user: User | None) -> Message | None:
    """Plans the moved-visit message after a change of the visit's time, or drops it."""
    cancel_all(waiting_moves(booking), _("The visit was changed again."))
    cancel_moved_care(booking)
    start = visit_start(booking)
    reminded = (
        Message.objects.filter(booking=booking, kind=MessageKind.REMINDER, status__in=WENT)
        .order_by("-due_at", "-pk")
        .first()
    )
    now = timezone.now()
    if start is None or start <= now or reminded is None or reminded.visit_starts_at == start:
        return None
    settings = messaging_settings(booking.tenant)
    due = soon(now + MOVED_DELAY, start, booking)
    return _write(booking, MessageKind.MOVED, settings.moved_channel, due, start, user)


def after_salon_cancel(booking: Booking, user: User | None) -> Message | None:
    """Tells the client that the salon cancelled her visit ("Powiadom klientkę"), if still ahead."""
    cancel_all(waiting_moves(booking), _("The visit was cancelled."))
    start = visit_start(booking)
    now = timezone.now()
    if start is None or start <= now:
        return None
    settings = messaging_settings(booking.tenant)
    due = soon(now, start, booking)
    return _write(booking, MessageKind.CANCELLED, settings.cancelled_channel, due, start, user)
