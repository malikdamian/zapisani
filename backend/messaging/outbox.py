"""The outbox (ADR 011): automatic messages are created when due and every due row is sent.

A beat task runs ``run_outbox`` every 5 minutes. Rows are created from the visit as it is at that
moment and checked again right before sending, so a visit moved or cancelled after the row was
created does not get a wrong message.
"""

import datetime as dt
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from smtplib import SMTPException
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Case, Exists, Min, OuterRef, QuerySet, Value, When
from django.utils import timezone
from django.utils.translation import gettext as _

from bookings.models import Booking, BookingStatus
from clients.models import ConsentPurpose
from sales.models import Sale

from .care import add_to_reminder
from .models import (
    PROMOTION_KINDS,
    CampaignStatus,
    CareMessage,
    Channel,
    ChannelChoice,
    Message,
    MessageKind,
    MessageStatus,
    MessagingSettings,
    ReminderTiming,
)
from .providers import Sms, SmsError, SmsProvider, get_sms_provider, send_email
from .recipients import Recipient, Skip, consent_implied, recipient_for
from .rendering import (
    email_body,
    empty_variables,
    empty_variables_text,
    render,
    salon_values,
    visit_values,
)
from .sms_text import count_sms, sms_text
from .templates import messaging_settings, template_for

logger = logging.getLogger(__name__)

REMINDER_HOURS = {
    ReminderTiming.HOURS_2: 2,
    ReminderTiming.HOURS_12: 12,
    ReminderTiming.HOURS_24: 24,
    ReminderTiming.HOURS_48: 48,
}
# A visit booked closer to its start than this gets no reminder.
LATE_BOOKING = dt.timedelta(hours=3)
# Visits whose reminder can fall due now: the longest timing, moved to the evening before.
LOOK_AHEAD = dt.timedelta(hours=48 + 24)
# A visit before this hour gets its night-time reminder the evening before, not in the morning.
EARLY_VISIT = dt.time(10)
BATCH_SIZE = 50
# Provider errors retry 3 times (ADR 011): after 5, 15 and 45 minutes.
RETRY_DELAYS = (dt.timedelta(minutes=5), dt.timedelta(minutes=15), dt.timedelta(minutes=45))
# A row left "sending" by a worker that stopped is sent again; SMSAPI's check_idx keeps a message
# that did go out from going twice.
STALE_SENDING = dt.timedelta(minutes=10)
SMSAPI_DUPLICATE_IDX = 53
VISIT_STATUSES_FOR_REMINDERS = (BookingStatus.SCHEDULED, BookingStatus.CONFIRMED)


# --- When --------------------------------------------------------------------------------------


def reminder_due(start: dt.datetime, settings: MessagingSettings, zone: ZoneInfo) -> dt.datetime:
    if settings.reminder_timing == ReminderTiming.DAY_BEFORE_18:
        day_before = start.astimezone(zone).date() - dt.timedelta(days=1)
        return dt.datetime.combine(day_before, dt.time(18), tzinfo=zone)
    return start - dt.timedelta(hours=REMINDER_HOURS[ReminderTiming(settings.reminder_timing)])


def in_quiet_hours(moment: dt.datetime, settings: MessagingSettings, zone: ZoneInfo) -> bool:
    start, end = settings.quiet_hours_start, settings.quiet_hours_end
    local = moment.astimezone(zone).time()
    if start == end:
        return False
    if start < end:
        return start <= local < end
    return local >= start or local < end


def after_quiet_hours(
    moment: dt.datetime, settings: MessagingSettings, zone: ZoneInfo
) -> dt.datetime:
    """``moment``, or the end of the quiet hours it falls in."""
    if not in_quiet_hours(moment, settings, zone):
        return moment
    local = moment.astimezone(zone)
    morning_day = (
        local.date()
        if local.time() < settings.quiet_hours_end
        else local.date() + dt.timedelta(days=1)
    )
    return dt.datetime.combine(morning_day, settings.quiet_hours_end, tzinfo=zone)


def send_time(
    due: dt.datetime, visit_start: dt.datetime, settings: MessagingSettings, zone: ZoneInfo
) -> dt.datetime:
    """When a message due at ``due`` may go (DECISIONS.md "SMS / e-mail", quiet hours).

    In quiet hours it waits for their end, unless the visit starts before 10:00 that morning:
    then it goes the evening before, an hour before the quiet hours begin (20:00 by default).
    """
    morning = after_quiet_hours(due, settings, zone)
    if morning == due:
        return due
    morning_day = morning.astimezone(zone).date()
    visit = visit_start.astimezone(zone)
    if visit.date() == morning_day and visit.time() < max(EARLY_VISIT, settings.quiet_hours_end):
        evening = dt.datetime.combine(
            morning_day - dt.timedelta(days=1), settings.quiet_hours_start, tzinfo=zone
        ) - dt.timedelta(hours=1)
        return evening
    return morning


# --- Creating reminders ------------------------------------------------------------------------


@dataclass(frozen=True)
class Text:
    """What a message says in one channel, with its variables."""

    channel: str
    subject: str
    text: str


@dataclass(frozen=True)
class Choice:
    channel: str
    recipient: Recipient | Skip


def choose_channel(booking: Booking, kind: str, rule: str) -> Choice | None:
    """The channel a message goes by under the salon's rule; ``None`` when its templates are off.

    With "SMS, or e-mail when SMS is not possible" an SMS that cannot go becomes an e-mail; when
    neither can go, the SMS is skipped with both reasons. A template that uses salon data missing
    in the settings cannot go either.
    """
    tenant = booking.tenant
    channels = [Channel.EMAIL] if rule == ChannelChoice.EMAIL else [Channel.SMS]
    if rule == ChannelChoice.SMS_OR_EMAIL:
        channels.append(Channel.EMAIL)
    templates = [template_for(tenant, kind, channel) for channel in channels]
    templates = [template for template in templates if template.is_enabled]
    if not templates:
        return None
    return choose_text(booking, [Text(t.channel, t.subject, t.text) for t in templates], kind)


def choose_text(booking: Booking, texts: Sequence[Text], kind: str) -> Choice:
    """The first of the texts that can go to the client, or why none can."""
    salon = salon_values(booking.tenant, messaging_settings(booking.tenant))
    reasons = []
    for text in texts:
        recipient = recipient_for(
            booking.client, text.channel, implied=consent_implied(booking, kind)
        )
        if isinstance(recipient, Recipient):
            empty = empty_variables(salon, text.subject, text.text)
            if not empty:
                return Choice(text.channel, recipient)
            recipient = Skip(empty_variables_text(empty))
        # "SMS: Brak numeru telefonu. E-mail: Brak adresu e-mail.": the log says what was tried.
        reasons.append(f"{Channel(text.channel).label}: {recipient.reason}")
    return Choice(texts[0].channel, Skip(" ".join(reasons)))


def visit_start(booking: Booking) -> dt.datetime | None:
    start: dt.datetime | None = booking.items.aggregate(start=Min("starts_at"))["start"]
    return start


def create_message(
    booking: Booking,
    kind: str,
    choice: Choice,
    due_at: dt.datetime,
    start: dt.datetime,
    settings: MessagingSettings,
) -> Message | None:
    """The row for a visit's automatic message; ``None`` when the visit already has one."""
    template = template_for(booking.tenant, kind, choice.channel)
    text = Text(choice.channel, template.subject, template.text)
    return write_message(booking, kind, choice, due_at, start, settings, text)


def write_message(
    booking: Booking,
    kind: str,
    choice: Choice,
    due_at: dt.datetime,
    start: dt.datetime,
    settings: MessagingSettings,
    text: Text,
    care_message: CareMessage | None = None,
) -> Message | None:
    message = Message(
        tenant=booking.tenant,
        client=booking.client,
        booking=booking,
        kind=kind,
        care_message=care_message,
        channel=choice.channel,
        due_at=due_at,
        visit_starts_at=start,
    )
    if isinstance(choice.recipient, Skip):
        message.status = MessageStatus.SKIPPED
        message.error = choice.recipient.reason
    else:
        message.recipient = choice.recipient.address
    fill_text(message, text.subject, text.text, visit_values(booking, settings), settings)
    try:
        with transaction.atomic():
            message.save()
    except IntegrityError:
        # Another run created it a moment ago (the unique constraints of ADR 011).
        return None
    return message


def fill_text(
    message: Message, subject: str, text: str, values: dict[str, str], settings: MessagingSettings
) -> None:
    if message.channel == Channel.SMS:
        message.text = sms_text(render(text, values), settings.strip_diacritics)
        message.parts = count_sms(message.text).parts
    else:
        message.subject = render(subject, values)
        message.text = email_body(text, values)


def reminder_candidates(now: dt.datetime) -> QuerySet[Booking]:
    has_reminder = Message.objects.filter(
        booking=OuterRef("pk"), kind=MessageKind.REMINDER
    ).exclude(status=MessageStatus.CANCELLED)
    return (
        Booking.objects.filter(tenant__is_active=True, status__in=VISIT_STATUSES_FOR_REMINDERS)
        .annotate(start=Min("items__starts_at"))
        .filter(start__gt=now, start__lte=now + LOOK_AHEAD)
        .exclude(Exists(has_reminder))
        .select_related("tenant", "client")
        .order_by("start", "pk")
    )


def create_due_reminders(now: dt.datetime | None = None) -> int:
    """Creates the reminders whose time has come; returns how many."""
    from .care_visits import reminder_texts

    now = now or timezone.now()
    created = 0
    settings_of: dict[int, MessagingSettings] = {}
    for booking in reminder_candidates(now):
        settings = settings_of.get(booking.tenant_id) or messaging_settings(booking.tenant)
        settings_of[booking.tenant_id] = settings
        if not settings.reminders_enabled:
            continue
        start: dt.datetime = booking.start  # type: ignore[attr-defined]
        if booking.created_at > start - LATE_BOOKING:
            continue
        zone = ZoneInfo(booking.tenant.time_zone)
        planned = send_time(reminder_due(start, settings, zone), start, settings, zone)
        if planned > now:
            continue
        # Usually now; a reminder that is late (the app was down, the visit was booked after its
        # time) still keeps the quiet hours.
        due_at = send_time(now, start, settings, zone)
        if due_at < now or due_at >= start:
            # Its evening passed and the morning is too late: no reminder in the night.
            continue
        choice = choose_channel(booking, MessageKind.REMINDER, settings.reminder_channel)
        if choice is None:
            continue
        template = template_for(booking.tenant, MessageKind.REMINDER, choice.channel)
        advice = reminder_texts(booking, choice.channel, start, settings)
        text = Text(
            choice.channel,
            template.subject,
            add_to_reminder(template.text, advice, choice.channel),
        )
        if write_message(booking, MessageKind.REMINDER, choice, due_at, start, settings, text):
            created += 1
    return created


# --- Sending -----------------------------------------------------------------------------------


def claim_due_messages(now: dt.datetime, limit: int = BATCH_SIZE) -> list[Message]:
    """Marks a batch of due rows as sending and returns them, messages about visits before
    promotions. ``skip_locked`` lets two workers run at once without taking the same row."""
    with transaction.atomic():
        stale = Message.objects.select_for_update(skip_locked=True).filter(
            status=MessageStatus.SENDING, updated_at__lt=timezone.now() - STALE_SENDING
        )
        for row in stale:
            row.status = MessageStatus.SCHEDULED
            row.save(update_fields=["status", "updated_at"])
        rows = list(
            Message.objects.select_for_update(skip_locked=True)
            .filter(status=MessageStatus.SCHEDULED, due_at__lte=now)
            .order_by(
                Case(When(kind__in=PROMOTION_KINDS, then=Value(1)), default=Value(0)),
                "due_at",
                "pk",
            )[:limit]
        )
        for row in rows:
            row.status = MessageStatus.SENDING
            row.save(update_fields=["status", "updated_at"])
    return rows


def check_before_sending(message: Message, now: dt.datetime) -> tuple[str, str] | None:
    """Why the message must not go now: (status, reason), or ``None`` when it may go."""
    booking = message.booking
    # Only a code has no client, and a code never waits in the outbox.
    assert message.client is not None
    if booking is not None and message.kind == MessageKind.REMINDER:
        if not messaging_settings(message.tenant).reminders_enabled:
            return MessageStatus.CANCELLED, _("Reminders are turned off.")
        if booking.status not in VISIT_STATUSES_FOR_REMINDERS:
            return MessageStatus.CANCELLED, _("The visit was cancelled.")
        start = visit_start(booking)
        if start is None or start <= now:
            return MessageStatus.CANCELLED, _("The visit has already started.")
        if start != message.visit_starts_at:
            return MessageStatus.CANCELLED, _("The visit was moved.")
    if booking is not None and message.kind == MessageKind.AFTER_VISIT:
        closed = booking.status == BookingStatus.COMPLETED and (
            Sale.objects.filter(booking=booking, is_voided=False).exists()
        )
        if not closed:
            return MessageStatus.CANCELLED, _("The visit is not closed any more.")
    if booking is not None and message.kind == MessageKind.CONFIRMATION:
        if booking.status not in VISIT_STATUSES_FOR_REMINDERS:
            return MessageStatus.CANCELLED, _("The visit was cancelled.")
        if visit_start(booking) != message.visit_starts_at:
            return MessageStatus.CANCELLED, _("The visit was moved.")
    if booking is not None and message.kind == MessageKind.MOVED:
        if booking.status not in VISIT_STATUSES_FOR_REMINDERS:
            return MessageStatus.CANCELLED, _("The visit was cancelled.")
        if visit_start(booking) != message.visit_starts_at:
            return MessageStatus.CANCELLED, _("The visit was changed again.")
    restored = booking is not None and booking.status != BookingStatus.CANCELLED_SALON
    if message.kind == MessageKind.CANCELLED and restored:
        return MessageStatus.CANCELLED, _("The visit was restored.")
    campaign = message.campaign
    if campaign is not None:
        if campaign.status != CampaignStatus.CONFIRMED:
            return MessageStatus.CANCELLED, _("The promotion was stopped.")
        if message.client.is_archived:
            return MessageStatus.SKIPPED, _("The client is archived.")
    if message.kind == MessageKind.CARE:
        from .care_visits import problem_before_sending as care_problem

        problem = care_problem(message, now)
        if problem is not None:
            return problem
    if message.kind == MessageKind.RETURN_VISIT:
        from .returns import problem_before_sending

        problem = problem_before_sending(message, now)
        if problem is not None:
            return problem
    is_promotion = message.kind in PROMOTION_KINDS
    recipient = recipient_for(
        message.client,
        message.channel,
        purpose=ConsentPurpose.MARKETING if is_promotion else ConsentPurpose.NOTIFICATIONS,
        ignore_consent=message.consent_overridden,
        implied=consent_implied(booking, message.kind),
    )
    if isinstance(recipient, Skip):
        return MessageStatus.SKIPPED, recipient.reason
    if campaign is not None and recipient.address != message.recipient:
        # Her phone changed after confirming, to one that gets this campaign already.
        same_phone = Message.objects.filter(campaign=campaign, recipient=recipient.address)
        if same_phone.exclude(pk=message.pk).exists():
            return MessageStatus.SKIPPED, _("Another client with this phone gets the promotion.")
    message.recipient = recipient.address
    return None


def finish(message: Message, status: str, error: str = "") -> None:
    message.status = status
    message.error = error[:500]
    message.save()


def cancel_all(messages: QuerySet[Message], reason: str) -> None:
    """Cancels the rows one by one, so each change is in their history."""
    for message in messages.select_for_update():
        finish(message, MessageStatus.CANCELLED, reason)


def send_message(message: Message, provider: SmsProvider, now: dt.datetime) -> None:
    if message.kind in PROMOTION_KINDS:
        # A long campaign, or a retry, can reach the quiet hours: the rest goes in the morning.
        zone = ZoneInfo(message.tenant.time_zone)
        allowed = after_quiet_hours(now, messaging_settings(message.tenant), zone)
        if allowed != now:
            message.due_at = allowed
            finish(message, MessageStatus.SCHEDULED)
            return
    problem = check_before_sending(message, now)
    if problem is not None:
        finish(message, *problem)
        return
    message.attempts += 1
    try:
        if message.channel == Channel.SMS:
            settings = messaging_settings(message.tenant)
            sent = provider.send(
                Sms(
                    to=message.recipient,
                    text=message.text,
                    sender=settings.sms_sender,
                    idx=message.idx,
                )
            )
            message.provider_id = sent.provider_id
            message.parts = sent.parts or message.parts
            message.cost = sent.cost
        else:
            send_email(
                message.recipient, message.subject, message.text, messaging_settings(message.tenant)
            )
    except SmsError as error:
        if error.code == SMSAPI_DUPLICATE_IDX:
            # It went out on an earlier try whose answer was lost.
            message.sent_at = message.sent_at or now
            finish(message, MessageStatus.SENT)
            return
        retry_or_fail(message, str(error), permanent=error.permanent, now=now)
        return
    except (OSError, SMTPException) as error:
        retry_or_fail(message, str(error), permanent=False, now=now)
        return
    message.sent_at = now
    finish(message, MessageStatus.SENT)


def retry_or_fail(message: Message, error: str, permanent: bool, now: dt.datetime) -> None:
    if permanent or message.attempts > len(RETRY_DELAYS):
        logger.warning("Message %s failed: %s", message.pk, error)
        finish(message, MessageStatus.FAILED, error)
        return
    message.due_at = now + RETRY_DELAYS[message.attempts - 1]
    finish(message, MessageStatus.SCHEDULED, error)


def _send_claimed(message: Message, provider: SmsProvider, now: dt.datetime) -> None:
    try:
        send_message(message, provider, now)
    except Exception as error:
        # One broken row must not stop the others; it is tried again later.
        logger.exception("Sending message %s failed", message.pk)
        retry_or_fail(message, f"{type(error).__name__}: {error}", False, now)


def send_one(pk: int) -> None:
    """Sends a waiting row now, unless a worker has just taken it."""
    with transaction.atomic():
        message = (
            Message.objects.select_for_update(skip_locked=True)
            .filter(pk=pk, status=MessageStatus.SCHEDULED)
            .first()
        )
        if message is None:
            return
        message.status = MessageStatus.SENDING
        message.save(update_fields=["status", "updated_at"])
    _send_claimed(message, get_sms_provider(), timezone.now())


def send_due_messages(now: dt.datetime | None = None, provider: SmsProvider | None = None) -> int:
    """Sends every due row, batch after batch; returns how many rows were handled."""
    provider = provider or get_sms_provider()
    handled = 0
    # The clock is read again and again: a campaign can take many minutes.
    while batch := claim_due_messages(now or timezone.now()):
        for message in batch:
            _send_claimed(message, provider, now or timezone.now())
        handled += len(batch)
    return handled


def run_outbox(now: dt.datetime | None = None) -> tuple[int, int]:
    """Creates the due automatic messages and sends every due row: (created, sent)."""
    # Imported here: these modules build on this one.
    from .after_visit import create_due_after_visit_messages
    from .care_visits import create_due_care_messages
    from .returns import create_due_return_messages

    started = now or timezone.now()
    created = (
        create_due_reminders(started)
        + create_due_care_messages(started)
        + create_due_after_visit_messages(started)
        + create_due_return_messages(started)
    )
    return created, send_due_messages(now)
