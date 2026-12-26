"""The advice a visit gets and when (DECISIONS.md "Care messages", CARE-2).

A message is a row of the outbox, created when it is due (ADR 011) and at most once per visit,
``CareMessage`` and visit start. A text with the reminder has no row of its own: the reminder is
built with it. "Pomiń" writes a skipped row for all of them, so nothing creates one later.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db.models import Min, TextChoices
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import Booking, BookingItem
from clients.models import Client
from core.models import Tenant, User
from services.models import Service

from .care import in_order
from .closed_visits import (
    GIVEN,
    LATE_CHECKOUT,
    TOO_LATE,
    active_sale,
    closed_sales,
    is_closed,
    visit_times,
)
from .models import (
    MAX_CARE_DAYS,
    CareMessage,
    CareMoment,
    CareSetService,
    Channel,
    ChannelChoice,
    Message,
    MessageKind,
    MessageStatus,
    MessagingSettings,
)
from .outbox import (
    LATE_BOOKING,
    VISIT_STATUSES_FOR_REMINDERS,
    Choice,
    Text,
    after_quiet_hours,
    cancel_all,
    choose_channel,
    choose_text,
    fill_text,
    reminder_due,
    send_time,
    visit_start,
    write_message,
)
from .recipients import Skip
from .rendering import (
    date_text,
    empty_variables,
    joined,
    render,
    salon_values,
    time_text,
    visit_values,
)
from .templates import messaging_settings

# Someone who books after the usual time gets the message a little later, not during the call.
AFTER_BOOKING = dt.timedelta(hours=1)
# A moved visit gets a message again only when it would come so much later than the first one.
AGAIN_AFTER_DAYS = 3


@dataclass(frozen=True)
class Advice:
    message: CareMessage
    # The set was switched on, got the service or its moment by then: earlier moments send nothing.
    since: dt.datetime


def advice_of(bookings: Collection[Booking]) -> dict[int, list[Advice]]:
    """The approved and active advice for each visit."""
    services: defaultdict[int, set[int]] = defaultdict(set)
    items = BookingItem.objects.filter(booking__in=bookings).values_list("booking_id", "service_id")
    for booking_id, service_id in items:
        services[booking_id].add(service_id)
    return advice_for_services(services)


def advice_for_services(services: Mapping[int, set[int]]) -> dict[int, list[Advice]]:
    """The advice for each group of services; two services of one set give it once."""
    links = {
        link.service_id: link
        for link in CareSetService.objects.filter(
            service__in=set().union(*services.values()),
            care_set__is_active=True,
            care_set__approved_at__isnull=False,
        )
        .select_related("care_set")
        .prefetch_related("care_set__messages")
    }
    found: dict[int, list[Advice]] = {}
    for key, service_ids in services.items():
        of_visit = [links[pk] for pk in sorted(service_ids) if pk in links]
        advice = []
        for care_set in dict.fromkeys(link.care_set for link in of_visit):
            added = min(link.added_at for link in of_visit if link.care_set == care_set)
            on = max(care_set.active_since or added, added)
            advice += [
                Advice(message, max(on, message.timing_since))
                for message in in_order(care_set.messages.all())
            ]
        found[key] = advice
    return found


def advice_for(booking: Booking, moment: str | None = None) -> list[Advice]:
    found = advice_of([booking]).get(booking.pk, [])
    return [advice for advice in found if moment in (None, advice.message.moment)]


# --- When --------------------------------------------------------------------------------------


def before_time(
    message: CareMessage,
    start: dt.datetime,
    known_since: dt.datetime,
    settings: MessagingSettings,
    zone: ZoneInfo,
) -> dt.datetime | None:
    """When the advice goes to a visit that has its time since ``known_since``; ``None`` when that
    was too late: less than half of the message's days was left."""
    days = message.days or 0
    day = start.astimezone(zone).date() - dt.timedelta(days=days)
    due = dt.datetime.combine(day, settings.care_send_time, tzinfo=zone)
    if known_since > due:
        if start - known_since < dt.timedelta(days=days) / 2:
            return None
        due = known_since + AFTER_BOOKING
    due = after_quiet_hours(due, settings, zone)
    return due if due < start else None


def after_time(
    message: CareMessage,
    end: dt.datetime,
    checkout_at: dt.datetime,
    settings: MessagingSettings,
    zone: ZoneInfo,
) -> dt.datetime | None:
    if checkout_at > end + LATE_CHECKOUT:
        return None
    due = checkout_at
    if message.hours:
        due = max(end + dt.timedelta(hours=message.hours), checkout_at)
    return after_quiet_hours(due, settings, zone)


def in_time(due: dt.datetime | None, since: dt.datetime, now: dt.datetime) -> bool:
    """Whether a message due at ``due`` still goes: not for a moment before the advice applied,
    and not when the app was down for long."""
    return due is not None and due >= since and now - due <= TOO_LATE


def known_since(booking: Booking) -> dt.datetime:
    return booking.planned_at or booking.created_at


def care_rows(bookings: Collection[Booking]) -> defaultdict[int, list[Message]]:
    rows: defaultdict[int, list[Message]] = defaultdict(list)
    messages = Message.objects.filter(booking__in=bookings, kind=MessageKind.CARE).exclude(
        status=MessageStatus.CANCELLED
    )
    for row in messages.select_related("care_message__care_set").order_by("pk"):
        rows[row.booking_id or 0].append(row)
    return rows


def earlier_row(
    rows: Iterable[Message],
    message: CareMessage,
    start: dt.datetime,
    due: dt.datetime | None,
    zone: ZoneInfo,
) -> Message | None:
    """The row that makes a new one unnecessary: for this start of the visit, or for an earlier
    start when the message would not come at least 3 days later now."""
    for row in rows:
        if row.care_message_id != message.pk:
            continue
        if row.visit_starts_at == start or due is None:
            return row
        later = due.astimezone(zone).date() - row.due_at.astimezone(zone).date()
        if later.days < AGAIN_AFTER_DAYS:
            return row
    return None


# --- Creating ----------------------------------------------------------------------------------


def care_texts(message: CareMessage) -> list[Text]:
    return [
        Text(Channel.SMS, "", message.sms_text),
        Text(Channel.EMAIL, message.email_subject, message.email_text),
    ]


def care_choice(booking: Booking, message: CareMessage, settings: MessagingSettings) -> Choice:
    rule = settings.care_channel
    channels = {
        ChannelChoice.SMS.value: [Channel.SMS],
        ChannelChoice.EMAIL.value: [Channel.EMAIL],
    }.get(rule, [Channel.SMS, Channel.EMAIL])
    texts = [text for text in care_texts(message) if text.channel in channels]
    return choose_text(booking, texts, MessageKind.CARE)


def write_care(
    booking: Booking,
    message: CareMessage,
    choice: Choice,
    due_at: dt.datetime,
    start: dt.datetime,
    settings: MessagingSettings,
) -> Message | None:
    text = next(text for text in care_texts(message) if text.channel == choice.channel)
    return write_message(
        booking, MessageKind.CARE, choice, due_at, start, settings, text, care_message=message
    )


def create_due_before_messages(now: dt.datetime) -> int:
    visits = list(
        Booking.objects.filter(
            tenant__is_active=True,
            status__in=VISIT_STATUSES_FOR_REMINDERS,
            items__service__care_sets__approved_at__isnull=False,
            items__service__care_sets__is_active=True,
        )
        # The first start of all services, not only of the ones with advice.
        .filter(pk__in=Booking.objects.filter(items__starts_at__gt=now).values("pk"))
        .distinct()
        .select_related("tenant", "client")
        .order_by("pk")
    )
    starts = dict(
        BookingItem.objects.filter(booking__in=visits)
        .values_list("booking_id")
        .annotate(start=Min("starts_at"))
        .values_list("booking_id", "start")
    )
    advice_by_visit, rows = advice_of(visits), care_rows(visits)
    settings_of: dict[int, MessagingSettings] = {}
    created = 0
    for booking in visits:
        start = starts[booking.pk]
        if not now < start <= now + dt.timedelta(days=MAX_CARE_DAYS + 1):
            continue
        settings = settings_of.get(booking.tenant_id) or messaging_settings(booking.tenant)
        settings_of[booking.tenant_id] = settings
        zone = ZoneInfo(booking.tenant.time_zone)
        for advice in advice_by_visit.get(booking.pk, []):
            message = advice.message
            if message.moment != CareMoment.BEFORE:
                continue
            due = before_time(message, start, known_since(booking), settings, zone)
            if due is None or due > now or not in_time(due, advice.since, now):
                continue
            if earlier_row(rows.get(booking.pk, []), message, start, due, zone):
                continue
            due_at = after_quiet_hours(now, settings, zone)
            if due_at >= start:
                continue
            choice = care_choice(booking, message, settings)
            if write_care(booking, message, choice, due_at, start, settings):
                created += 1
    return created


def create_due_after_messages(now: dt.datetime) -> int:
    sales = list(closed_sales(now))
    visits = [sale.booking for sale in sales if sale.booking is not None]
    advice_by_visit, rows = advice_of(visits), care_rows(visits)
    settings_of: dict[int, MessagingSettings] = {}
    created = 0
    for sale in sales:
        booking = sale.booking
        start: dt.datetime | None = sale.start  # type: ignore[attr-defined]
        end: dt.datetime | None = sale.end  # type: ignore[attr-defined]
        if booking is None or start is None or end is None:
            continue
        settings = settings_of.get(booking.tenant_id) or messaging_settings(booking.tenant)
        settings_of[booking.tenant_id] = settings
        zone = ZoneInfo(booking.tenant.time_zone)
        for advice in advice_by_visit.get(booking.pk, []):
            message = advice.message
            if message.moment != CareMoment.AFTER:
                continue
            due = after_time(message, end, sale.created_at, settings, zone)
            if due is None or due > now or not in_time(due, advice.since, now):
                continue
            if any(row.care_message_id == message.pk for row in rows.get(booking.pk, [])):
                continue
            choice = care_choice(booking, message, settings)
            due_at = after_quiet_hours(now, settings, zone)
            if write_care(booking, message, choice, due_at, start, settings):
                created += 1
    return created


def create_due_care_messages(now: dt.datetime | None = None) -> int:
    """Creates the advice whose time has come; returns how many messages."""
    now = now or timezone.now()
    return create_due_before_messages(now) + create_due_after_messages(now)


def reminder_texts(
    booking: Booking, channel: str, start: dt.datetime, settings: MessagingSettings
) -> list[str]:
    """The advice that goes with the visit's reminder. A text that needs missing salon data is
    left out: the reminder is more important."""
    skipped = {
        row.care_message_id
        for row in care_rows([booking])[booking.pk]
        if row.visit_starts_at == start
    }
    values = visit_values(booking, settings)
    texts = [
        text.text
        for advice in advice_for(booking, CareMoment.WITH_REMINDER)
        if advice.message.pk not in skipped
        for text in care_texts(advice.message)
        if text.channel == channel
    ]
    return [text for text in texts if not empty_variables(values, text)]


def problem_before_sending(message: Message, now: dt.datetime) -> tuple[str, str] | None:
    """Why a care message must not go any more: (status, reason)."""
    booking, care_message = message.booking, message.care_message
    assert booking is not None and care_message is not None
    care_set = care_message.care_set
    if care_message.is_archived or not care_set.is_active:
        return MessageStatus.CANCELLED, _("This advice is turned off.")
    if care_message.moment == CareMoment.AFTER:
        if not is_closed(booking):
            return MessageStatus.CANCELLED, _("The visit is not closed any more.")
        return None
    if booking.status not in VISIT_STATUSES_FOR_REMINDERS:
        return MessageStatus.CANCELLED, _("The visit was cancelled.")
    start = visit_start(booking)
    if start is None or start <= now:
        return MessageStatus.CANCELLED, _("The visit has already started.")
    if start != message.visit_starts_at:
        return MessageStatus.CANCELLED, _("The visit was moved.")
    return None


# --- Changes of the visit ----------------------------------------------------------------------


def cancel_moved_care(booking: Booking) -> None:
    """A moved visit: the advice that waits was planned for the old time."""
    waiting = Message.objects.filter(
        booking=booking, kind=MessageKind.CARE, status=MessageStatus.SCHEDULED
    ).exclude(visit_starts_at=visit_start(booking))
    cancel_all(waiting, _("The visit was moved."))


def cancel_after_care(booking: Booking) -> None:
    """A voided sale: after-care that has not gone yet is cancelled; closing the visit again plans
    it anew."""
    waiting = Message.objects.filter(
        booking=booking,
        kind=MessageKind.CARE,
        care_message__moment=CareMoment.AFTER,
        status__in=(MessageStatus.SCHEDULED, MessageStatus.SKIPPED),
    )
    cancel_all(waiting, _("The sale was voided."))


# --- After-care at checkout --------------------------------------------------------------------


@dataclass(frozen=True)
class CheckoutCare:
    """ "Wyślij zalecenia po zabiegu" at checkout."""

    offered: bool  # the visit has after-care that has not gone yet
    problem: str = ""  # why this client will not get it, e.g. no consent


def checkout_care(booking: Booking, now: dt.datetime | None = None) -> CheckoutCare:
    now = now or timezone.now()
    settings = messaging_settings(booking.tenant)
    zone = ZoneInfo(booking.tenant.time_zone)
    _start, end = visit_times(booking)
    done = {row.care_message_id for row in care_rows([booking])[booking.pk]}
    waiting = [
        advice.message
        for advice in advice_for(booking, CareMoment.AFTER)
        if advice.message.pk not in done
        and end is not None
        and in_time(after_time(advice.message, end, now, settings, zone), advice.since, now)
    ]
    if not waiting:
        return CheckoutCare(offered=False)
    choices = [care_choice(booking, message, settings) for message in waiting]
    reasons = [choice.recipient.reason for choice in choices if isinstance(choice.recipient, Skip)]
    return CheckoutCare(offered=True, problem=reasons[0] if len(reasons) == len(choices) else "")


def after_care_goes(
    booking: Booking, checkout_at: dt.datetime, now: dt.datetime, settings: MessagingSettings
) -> bool:
    """Whether the client got or gets after-care, so that the thank-you waits for the next day."""
    zone = ZoneInfo(booking.tenant.time_zone)
    _start, end = visit_times(booking)
    rows = {row.care_message_id: row for row in care_rows([booking])[booking.pk]}
    for advice in advice_for(booking, CareMoment.AFTER):
        row = rows.get(advice.message.pk)
        if row is not None:
            if row.status in GIVEN:
                return True
            continue
        due = after_time(advice.message, end, checkout_at, settings, zone) if end else None
        if in_time(due, advice.since, now):
            choice = care_choice(booking, advice.message, settings)
            if not isinstance(choice.recipient, Skip):
                return True
    return False


def skip_after_care(booking: Booking, user: User) -> None:
    """ "Wyślij zalecenia po zabiegu" unticked."""
    done = {row.care_message_id for row in care_rows([booking])[booking.pk]}
    for advice in advice_for(booking, CareMoment.AFTER):
        if advice.message.pk not in done:
            now = timezone.now()
            _write_skipped(booking, advice.message, now, user, _("Unticked at checkout."))


# --- The visit panel ---------------------------------------------------------------------------


class CareState(TextChoices):
    PLANNED = "planned", "Planned"
    WENT = "went", "Went"
    SKIPPED = "skipped", "Skipped"
    NOT_SENT = "not_sent", "Will not go"


@dataclass(frozen=True)
class VisitCare:
    """One piece of advice in the visit panel."""

    message: CareMessage
    state: str
    text: str  # filled in, for staff who tell the client themselves
    channel: str = ""
    # Empty for after-care of a visit that is not closed yet.
    due_at: dt.datetime | None = None
    # Of the message that went.
    status: str = ""
    # Why it was or will be skipped, or will not go.
    problem: str = ""
    can_skip: bool = False
    can_restore: bool = False
    can_send: bool = False


def visit_care(booking: Booking, now: dt.datetime | None = None) -> list[VisitCare]:
    """Every care message of the visit, planned, gone and skipped, in the order they go."""
    now = now or timezone.now()
    start, _end = visit_times(booking)
    if start is None:
        return []
    settings = messaging_settings(booking.tenant)
    values = visit_values(booking, settings)
    rows = care_rows([booking])[booking.pk]
    advice = advice_for(booking)
    shown: dict[int, VisitCare] = {}
    for one in advice:
        entry = _entry(booking, one, rows, start, settings, now)
        if entry is not None:
            shown[one.message.pk] = entry
    # Advice that went before its set was switched off or the service was changed.
    for row in rows:
        message = row.care_message
        if message is not None and message.pk not in shown and row.status in GIVEN:
            shown[message.pk] = _of_row(row, message, closed=False)
    ordered = in_order_shown(shown)
    return [replace_text(entry, render(entry.message.sms_text, values)) for entry in ordered]


def in_order_shown(shown: dict[int, VisitCare]) -> list[VisitCare]:
    messages = [entry.message for entry in shown.values()]
    return [shown[message.pk] for message in in_order(messages, with_archived=True)]


def replace_text(entry: VisitCare, text: str) -> VisitCare:
    return VisitCare(**{**entry.__dict__, "text": text})


def _of_row(row: Message, message: CareMessage, closed: bool) -> VisitCare:
    waits = row.status == MessageStatus.SCHEDULED
    skipped = row.status == MessageStatus.SKIPPED
    state = CareState.PLANNED if waits else CareState.SKIPPED if skipped else CareState.WENT
    after = message.moment == CareMoment.AFTER
    return VisitCare(
        message=message,
        state=state,
        text="",
        channel=row.channel,
        due_at=row.sent_at or row.due_at,
        status=row.status,
        problem=row.error if not waits else "",
        can_skip=waits,
        # Skipped by a person, not because the client has no phone.
        can_restore=skipped and row.created_by_id is not None and not (after and closed),
        can_send=after and closed and (waits or skipped),
    )


def _entry(
    booking: Booking,
    advice: Advice,
    rows: list[Message],
    start: dt.datetime,
    settings: MessagingSettings,
    now: dt.datetime,
) -> VisitCare | None:
    message = advice.message
    if message.moment == CareMoment.AFTER:
        return _after_entry(booking, advice, rows, settings, now)
    zone = ZoneInfo(booking.tenant.time_zone)
    ahead = booking.status in VISIT_STATUSES_FOR_REMINDERS and start > now
    if message.moment == CareMoment.WITH_REMINDER:
        return _reminder_entry(booking, advice, rows, start, settings, now, ahead)
    due = before_time(message, start, known_since(booking), settings, zone)
    if row := earlier_row(rows, message, start, due, zone):
        return _of_row(row, message, closed=False)
    if not ahead:
        return None
    if due is None:
        return _not_sent(message, _("The visit is too soon for this message."))
    if not in_time(due, advice.since, now):
        return _not_sent(message, _("The time of this message has passed."))
    return _planned(booking, message, due, care_choice(booking, message, settings))


def _not_sent(message: CareMessage, problem: str, can_send: bool = False) -> VisitCare:
    return VisitCare(
        message=message, state=CareState.NOT_SENT, text="", problem=problem, can_send=can_send
    )


def _planned(
    booking: Booking,
    message: CareMessage,
    due: dt.datetime | None,
    choice: Choice,
    can_send: bool = False,
) -> VisitCare:
    return VisitCare(
        message=message,
        state=CareState.PLANNED,
        text="",
        channel=choice.channel,
        due_at=due,
        problem=choice.recipient.reason if isinstance(choice.recipient, Skip) else "",
        can_skip=True,
        can_send=can_send,
    )


def _after_entry(
    booking: Booking,
    advice: Advice,
    rows: list[Message],
    settings: MessagingSettings,
    now: dt.datetime,
) -> VisitCare | None:
    message = advice.message
    sale = active_sale(booking)
    closed = sale is not None and is_closed(booking)
    for row in reversed(rows):
        if row.care_message_id == message.pk:
            return _of_row(row, message, closed)
    if sale is None or not closed:
        if booking.status not in VISIT_STATUSES_FOR_REMINDERS:
            return None
        return _planned(booking, message, None, care_choice(booking, message, settings))
    _start, end = visit_times(booking)
    zone = ZoneInfo(booking.tenant.time_zone)
    due = after_time(message, end, sale.created_at, settings, zone) if end else None
    if not in_time(due, advice.since, now):
        return _not_sent(message, _("The time of this message has passed."), can_send=True)
    return _planned(booking, message, due, care_choice(booking, message, settings), can_send=True)


def _reminder_entry(
    booking: Booking,
    advice: Advice,
    rows: list[Message],
    start: dt.datetime,
    settings: MessagingSettings,
    now: dt.datetime,
    ahead: bool,
) -> VisitCare | None:
    message = advice.message
    for row in rows:
        if row.care_message_id == message.pk and row.visit_starts_at == start:
            return _of_row(row, message, closed=False)
    reminder = (
        Message.objects.filter(booking=booking, kind=MessageKind.REMINDER)
        .exclude(status=MessageStatus.CANCELLED)
        .first()
    )
    if reminder is not None:
        if reminder.created_at >= advice.since:
            return VisitCare(
                message=message,
                state=CareState.SKIPPED
                if reminder.status == MessageStatus.SKIPPED
                else CareState.WENT,
                text="",
                channel=reminder.channel,
                due_at=reminder.sent_at or reminder.due_at,
                status=reminder.status,
                problem=reminder.error,
            )
        return _not_sent(message, _("The reminder went before this advice was added."))
    if not ahead:
        return None
    if not settings.reminders_enabled:
        return _not_sent(message, _("Reminders are turned off."))
    if booking.created_at > start - LATE_BOOKING:
        return _not_sent(message, _("The visit is too soon for a reminder."))
    choice = choose_channel(booking, MessageKind.REMINDER, settings.reminder_channel)
    if choice is None:
        return _not_sent(message, _("The template of the reminder is off."))
    zone = ZoneInfo(booking.tenant.time_zone)
    due = send_time(reminder_due(start, settings, zone), start, settings, zone)
    return _planned(booking, message, max(due, now), choice)


# --- The visit form ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AdviceToTell:
    """Advice that no message will bring, so staff say it while booking."""

    message: CareMessage
    text: str
    problem: str


def advice_to_tell(
    tenant: Tenant,
    client: Client | None,
    services: Collection[Service],
    start: dt.datetime,
    booking: Booking | None = None,
) -> list[AdviceToTell]:
    """For a visit that is not saved yet, or a new time or services of ``booking``."""
    now = timezone.now()
    ids = {service.pk for service in services}
    if start <= now:
        return []
    if booking is not None:
        client = booking.client if client is None else client
        saved = set(booking.items.values_list("service_id", flat=True))
        if start == visit_start(booking) and ids == saved:
            return []  # Nothing changes; the visit panel shows it.
    settings = messaging_settings(tenant)
    zone = ZoneInfo(tenant.time_zone)
    local = start.astimezone(zone)
    values = {
        **salon_values(tenant, settings),
        "imie": client.first_name if client else "",
        "usluga": joined(service.name for service in services),
        "data": date_text(local.date()),
        "godzina": time_text(local),
    }
    rows = care_rows([booking])[booking.pk] if booking else []
    found = []
    for advice in advice_for_services({0: ids}).get(0, []):
        message = advice.message
        if any(row.care_message_id == message.pk and row.status in GIVEN for row in rows):
            continue
        problem = _problem_ahead(tenant, client, message, start, now, settings)
        if problem:
            # Without a client the text would start with a comma: ", from today...".
            text = render(message.sms_text, values).lstrip(" ,!.")
            found.append(AdviceToTell(message, text, problem))
    return found


def _problem_ahead(
    tenant: Tenant,
    client: Client | None,
    message: CareMessage,
    start: dt.datetime,
    now: dt.datetime,
    settings: MessagingSettings,
) -> str:
    """Why the message will not go to a visit booked now; empty when it will."""
    if message.moment == CareMoment.AFTER:
        return ""
    if message.moment == CareMoment.BEFORE:
        if before_time(message, start, now, settings, ZoneInfo(tenant.time_zone)) is None:
            return _("The visit is too soon for this message.")
    elif not settings.reminders_enabled:
        return _("Reminders are turned off.")
    elif now > start - LATE_BOOKING:
        return _("The visit is too soon for a reminder.")
    if client is None:
        return ""
    unsaved = Booking(tenant=tenant, client=client)
    choice: Choice | None
    if message.moment == CareMoment.BEFORE:
        choice = care_choice(unsaved, message, settings)
    else:
        choice = choose_channel(unsaved, MessageKind.REMINDER, settings.reminder_channel)
    if choice is None:
        return _("The template of the reminder is off.")
    return choice.recipient.reason if isinstance(choice.recipient, Skip) else ""


# --- By hand -----------------------------------------------------------------------------------


def _row(booking: Booking, message: CareMessage) -> Message | None:
    """The row that the panel shows for this advice."""
    start = visit_start(booking)
    rows = [row for row in care_rows([booking])[booking.pk] if row.care_message_id == message.pk]
    if start is None or message.moment == CareMoment.AFTER:
        return rows[-1] if rows else None
    if message.moment == CareMoment.WITH_REMINDER:
        return next((row for row in rows if row.visit_starts_at == start), None)
    settings, zone = messaging_settings(booking.tenant), ZoneInfo(booking.tenant.time_zone)
    due = before_time(message, start, known_since(booking), settings, zone)
    return earlier_row(rows, message, start, due, zone)


def _write_skipped(
    booking: Booking, message: CareMessage, due: dt.datetime, user: User, reason: str
) -> None:
    settings = messaging_settings(booking.tenant)
    channel = care_choice(booking, message, settings).channel
    start = visit_start(booking) or due
    row = write_care(booking, message, Choice(channel, Skip(reason)), due, start, settings)
    if row is not None:
        row.created_by = user
        row.save()


def skip_care(booking: Booking, message: CareMessage, user: User, reason: str) -> None:
    """ "Pomiń": the advice does not go, also when its time comes later."""
    row = _row(booking, message)
    if row is not None:
        if row.status != MessageStatus.SCHEDULED:
            raise ValidationError({"detail": _("This message cannot be skipped any more.")})
        row.status, row.error, row.created_by = MessageStatus.SKIPPED, reason, user
        row.save()
        return
    entry = next((e for e in visit_care(booking) if e.message.pk == message.pk), None)
    if entry is None or not entry.can_skip:
        raise ValidationError({"detail": _("This message cannot be skipped any more.")})
    _write_skipped(booking, message, entry.due_at or timezone.now(), user, reason)


def restore_care(booking: Booking, message: CareMessage) -> None:
    """ "Przywróć": the message is planned again as if nobody had skipped it."""
    row = _row(booking, message)
    if row is None or row.status != MessageStatus.SKIPPED:
        raise ValidationError({"detail": _("This message is not skipped.")})
    row.status, row.error = MessageStatus.CANCELLED, _("Restored by hand.")
    row.save()


def send_care_now(booking: Booking, message: CareMessage, user: User) -> None:
    """ "Wyślij teraz" for after-care: it goes with the next run of the outbox. It still needs
    consent and a contact, checked again before sending."""
    if message.moment != CareMoment.AFTER or not is_closed(booking):
        raise ValidationError(
            {"detail": _("Only advice after a closed visit can be sent by hand.")}
        )
    row = _row(booking, message)
    if row is not None and row.status not in (MessageStatus.SCHEDULED, MessageStatus.SKIPPED):
        raise ValidationError({"detail": _("The client already got this advice.")})
    settings = messaging_settings(booking.tenant)
    choice = care_choice(booking, message, settings)
    if isinstance(choice.recipient, Skip):
        raise ValidationError({"detail": choice.recipient.reason})
    now = timezone.now()
    if row is None:
        row = write_care(booking, message, choice, now, visit_start(booking) or now, settings)
        if row is None:
            raise ValidationError({"detail": _("The client already got this advice.")})
    else:
        # Written again: it may have been skipped because the settings had no phone.
        row.channel = choice.channel
        text = next(text for text in care_texts(message) if text.channel == choice.channel)
        fill_text(row, text.subject, text.text, visit_values(booking, settings), settings)
    row.status, row.error, row.due_at = MessageStatus.SCHEDULED, "", now
    row.recipient = choice.recipient.address
    row.created_by = user
    row.save()
