"""The message after a visit (DECISIONS.md "SMS / e-mail", MSG-4): a thank-you with the review link.

Only a visit closed through checkout gets one: right after the checkout, or some hours after the
end of the visit, never in the quiet hours, and at most once per client in the set number of days.
The beat task creates the row when it is due (ADR 011). Unticking "Wyślij podziękowanie" at
checkout or "Pomiń" in the visit panel writes a skipped row instead, so the beat task never
creates one; "Wyślij teraz" writes a row due now.
"""

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db.models import Exists, OuterRef, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import Booking, BookingStatus
from core.models import User
from sales.models import Sale

from .care_visits import after_care_goes
from .closed_visits import (
    GIVEN,
    LATE_CHECKOUT,
    TOO_LATE,
    active_sale,
    closed_sales,
    is_closed,
    visit_times,
)
from .models import AfterVisitMode, Message, MessageKind, MessageStatus, MessagingSettings
from .outbox import (
    Choice,
    after_quiet_hours,
    cancel_all,
    choose_channel,
    create_message,
    fill_text,
)
from .recipients import Skip
from .rendering import visit_values
from .templates import messaging_settings, template_for

# When the client gets advice after the visit, the thank-you comes the next day.
AFTER_CARE_DELAY = dt.timedelta(hours=24)


def after_visit_messages(booking: Booking) -> QuerySet[Message]:
    return Message.objects.filter(booking=booking, kind=MessageKind.AFTER_VISIT).exclude(
        status=MessageStatus.CANCELLED
    )


def planned_time(
    end: dt.datetime,
    checkout_at: dt.datetime,
    settings: MessagingSettings,
    zone: ZoneInfo,
    after_care: bool = False,
) -> dt.datetime | None:
    """When the thank-you for a visit closed at ``checkout_at`` goes; ``None`` when it does not.
    ``after_care``: the client gets advice too, so it waits for the next day."""
    if settings.after_visit_mode == AfterVisitMode.OFF or checkout_at > end + LATE_CHECKOUT:
        return None
    due = checkout_at
    if settings.after_visit_mode == AfterVisitMode.HOURS_AFTER:
        due = max(end + dt.timedelta(hours=settings.after_visit_hours), checkout_at)
    if after_care:
        due = max(due, end + AFTER_CARE_DELAY)
    return after_quiet_hours(due, settings, zone)


def recent_thanks(booking: Booking, settings: MessagingSettings, now: dt.datetime) -> bool:
    """Whether the client already got a thank-you in the set number of days."""
    if not settings.after_visit_min_days:
        return False
    return (
        Message.objects.filter(
            client=booking.client,
            kind=MessageKind.AFTER_VISIT,
            status__in=GIVEN,
            due_at__gte=now - dt.timedelta(days=settings.after_visit_min_days),
        )
        .exclude(booking=booking)
        .exists()
    )


def limit_reason(settings: MessagingSettings) -> str:
    return _("The client got a message after a visit in the last %(days)d days.") % {
        "days": settings.after_visit_min_days
    }


def candidates(now: dt.datetime) -> QuerySet[Sale]:
    has_message = Message.objects.filter(
        booking=OuterRef("booking"), kind=MessageKind.AFTER_VISIT
    ).exclude(status=MessageStatus.CANCELLED)
    return closed_sales(now).exclude(Exists(has_message))


def create_due_after_visit_messages(now: dt.datetime | None = None) -> int:
    """Creates the thank-you messages whose time has come; returns how many."""
    now = now or timezone.now()
    created = 0
    settings_of: dict[int, MessagingSettings] = {}
    for sale in candidates(now):
        booking = sale.booking
        assert booking is not None
        settings = settings_of.get(sale.tenant_id) or messaging_settings(booking.tenant)
        settings_of[sale.tenant_id] = settings
        start: dt.datetime | None = sale.start  # type: ignore[attr-defined]
        end: dt.datetime | None = sale.end  # type: ignore[attr-defined]
        if start is None or end is None:
            continue
        zone = ZoneInfo(booking.tenant.time_zone)
        due = planned_time(end, sale.created_at, settings, zone)
        if (
            due is not None
            and due <= now
            and after_care_goes(booking, sale.created_at, now, settings)
        ):
            due = planned_time(end, sale.created_at, settings, zone, after_care=True)
        if due is None or due > now or now - due > TOO_LATE:
            continue
        choice = choose_channel(booking, MessageKind.AFTER_VISIT, settings.after_visit_channel)
        if choice is None:
            continue
        if recent_thanks(booking, settings, now):
            choice = Choice(choice.channel, Skip(limit_reason(settings)))
        if create_message(booking, MessageKind.AFTER_VISIT, choice, now, start, settings):
            created += 1
    return created


# --- The visit panel and checkout --------------------------------------------------------------


@dataclass(frozen=True)
class Planned:
    """The thank-you a closed visit will get, or may get by hand."""

    due_at: dt.datetime | None  # None: not planned (the mode is off), only "Wyślij teraz"
    channel: str
    problem: str  # why it will be skipped, e.g. no consent; empty when it will go


def planned(booking: Booking, now: dt.datetime | None = None) -> Planned | None:
    """The thank-you the panel offers: ``None`` when the visit is not closed or has one already."""
    now = now or timezone.now()
    sale = active_sale(booking)
    if (
        booking.status != BookingStatus.COMPLETED
        or sale is None
        or after_visit_messages(booking).exists()
    ):
        return None
    settings = messaging_settings(booking.tenant)
    choice = choose_channel(booking, MessageKind.AFTER_VISIT, settings.after_visit_channel)
    if choice is None:
        return None
    _start, end = visit_times(booking)
    due = None
    if end is not None:
        zone = ZoneInfo(booking.tenant.time_zone)
        after_care = after_care_goes(booking, sale.created_at, now, settings)
        due = planned_time(end, sale.created_at, settings, zone, after_care)
        if due is not None and now - due > TOO_LATE:
            due = None
    problem = choice.recipient.reason if isinstance(choice.recipient, Skip) else ""
    # By hand ("Wyślij teraz") the limit of days does not count.
    if not problem and due is not None and recent_thanks(booking, settings, now):
        problem = limit_reason(settings)
    return Planned(due_at=due, channel=choice.channel, problem=problem)


def _closed(booking: Booking) -> None:
    if not is_closed(booking):
        raise ValidationError({"detail": _("Only a closed visit gets a message after the visit.")})


def skip_after_visit(booking: Booking, user: User, reason: str) -> Message | None:
    """Stops the thank-you of a visit: the planned one, or the one the beat task would create."""
    message = after_visit_messages(booking).first()
    if message is not None:
        if message.status != MessageStatus.SCHEDULED:
            raise ValidationError({"detail": _("This message cannot be skipped any more.")})
        message.status, message.error = MessageStatus.SKIPPED, reason
        message.save()
        return message
    settings = messaging_settings(booking.tenant)
    choice = choose_channel(booking, MessageKind.AFTER_VISIT, settings.after_visit_channel)
    if choice is None:
        return None
    start, _end = visit_times(booking)
    message = create_message(
        booking,
        MessageKind.AFTER_VISIT,
        Choice(choice.channel, Skip(reason)),
        timezone.now(),
        start or timezone.now(),
        settings,
    )
    if message is not None:
        message.created_by = user
        message.save()
    return message


def send_after_visit_now(booking: Booking, user: User) -> Message:
    """For "Wyślij teraz": the thank-you goes with the next run of the outbox, whatever the mode and
    the limit of days say. It still needs consent and a contact, checked again before sending."""
    _closed(booking)
    now = timezone.now()
    settings = messaging_settings(booking.tenant)
    message = after_visit_messages(booking).first()
    if message is not None and message.status not in (
        MessageStatus.SCHEDULED,
        MessageStatus.SKIPPED,
    ):
        raise ValidationError({"detail": _("This visit already got a message after the visit.")})
    choice = choose_channel(booking, MessageKind.AFTER_VISIT, settings.after_visit_channel)
    if choice is None:
        raise ValidationError({"detail": _("The template of the message after a visit is off.")})
    if isinstance(choice.recipient, Skip):
        raise ValidationError({"detail": choice.recipient.reason})
    if message is None:
        start, _end = visit_times(booking)
        created = create_message(
            booking, MessageKind.AFTER_VISIT, choice, now, start or now, settings
        )
        if created is None:
            raise ValidationError(
                {"detail": _("This visit already got a message after the visit.")}
            )
        message = created
    else:
        # Written again: it may have been skipped because the settings had no review link.
        message.channel = choice.channel
        template = template_for(booking.tenant, MessageKind.AFTER_VISIT, choice.channel)
        values = visit_values(booking, settings)
        fill_text(message, template.subject, template.text, values, settings)
    message.status, message.error, message.due_at = MessageStatus.SCHEDULED, "", now
    message.recipient = choice.recipient.address
    message.created_by = user
    message.save()
    return message


def cancel_after_visit(booking: Booking) -> None:
    """A voided sale: the thank-you that has not gone yet is cancelled, so closing the visit again
    plans a new one. One that went stays, and the visit gets no second."""
    waiting = after_visit_messages(booking).filter(
        status__in=(MessageStatus.SCHEDULED, MessageStatus.SKIPPED)
    )
    cancel_all(waiting, _("The sale was voided."))


@dataclass(frozen=True)
class CheckoutThanks:
    """ "Wyślij podziękowanie" at checkout."""

    offered: bool  # the mode and the template are on
    problem: str = ""  # why this client will not get it, e.g. no consent
    # When it goes if the visit is closed now, and when the client also gets after-care.
    due_at: dt.datetime | None = None
    due_at_with_care: dt.datetime | None = None


def checkout_thanks(booking: Booking) -> CheckoutThanks:
    settings = messaging_settings(booking.tenant)
    if settings.after_visit_mode == AfterVisitMode.OFF:
        return CheckoutThanks(offered=False)
    choice = choose_channel(booking, MessageKind.AFTER_VISIT, settings.after_visit_channel)
    if choice is None:
        return CheckoutThanks(offered=False)
    if isinstance(choice.recipient, Skip):
        return CheckoutThanks(offered=True, problem=choice.recipient.reason)
    if recent_thanks(booking, settings, timezone.now()):
        return CheckoutThanks(offered=True, problem=limit_reason(settings))
    now, (_start, end) = timezone.now(), visit_times(booking)
    if end is None:
        return CheckoutThanks(offered=True)
    zone = ZoneInfo(booking.tenant.time_zone)
    due_at = planned_time(end, now, settings, zone)
    if due_at is None:
        # Closed too late: it does not go, so there is nothing to choose.
        return CheckoutThanks(offered=False)
    return CheckoutThanks(
        offered=True,
        due_at=due_at,
        due_at_with_care=planned_time(end, now, settings, zone, after_care=True),
    )
