import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from django.core import mail
from django.utils import timezone

from bookings.models import BookingStatus
from bookings.tests.conftest import WARSAW, at
from clients.models import ConsentChannel
from messaging import providers
from messaging.models import Message, MessageStatus, MessagingSettings
from messaging.outbox import (
    claim_due_messages,
    create_due_reminders,
    reminder_due,
    run_outbox,
    send_due_messages,
    send_time,
)
from messaging.providers import FakeSmsProvider, SmsError
from messaging.templates import messaging_settings, template_for
from sales.tests.conftest import visit

from .conftest import consent

TUESDAY = dt.date(2027, 3, 16)
SUNDAY = dt.date(2027, 3, 14)


def warsaw(day, hour, minute=0):
    return dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=WARSAW)


def settings_with(**fields):
    return MessagingSettings(**fields)


@pytest.fixture
def zofia(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.email = "zofia@example.com"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    consent(salon.zofia, ConsentChannel.EMAIL)
    return salon.zofia


def reminders():
    return list(Message.objects.filter(kind="reminder").order_by("pk"))


# --- When --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("timing", "due"),
    [
        ("2h", warsaw(TUESDAY, 8)),
        ("12h", warsaw(SUNDAY + dt.timedelta(days=1), 22)),
        ("24h", warsaw(SUNDAY + dt.timedelta(days=1), 10)),
        ("48h", warsaw(SUNDAY, 10)),
        ("day_before_18", warsaw(SUNDAY + dt.timedelta(days=1), 18)),
    ],
)
def test_reminder_timings(timing, due):
    settings = settings_with(reminder_timing=timing)

    assert reminder_due(warsaw(TUESDAY, 10), settings, WARSAW) == due


QUIET = settings_with(quiet_hours_start=dt.time(21), quiet_hours_end=dt.time(8))


@pytest.mark.parametrize(
    ("due", "visit_start", "expected"),
    [
        # Outside quiet hours nothing changes.
        (warsaw(SUNDAY, 18), warsaw(TUESDAY, 9), warsaw(SUNDAY, 18)),
        # In the evening: waits for 8:00 the next morning.
        (warsaw(SUNDAY, 22), warsaw(TUESDAY, 9), warsaw(SUNDAY + dt.timedelta(days=1), 8)),
        # After midnight: 8:00 the same morning.
        (warsaw(TUESDAY, 3), warsaw(TUESDAY, 12), warsaw(TUESDAY, 8)),
        # The visit starts before 10:00 that morning: 20:00 the evening before.
        (warsaw(TUESDAY, 7), warsaw(TUESDAY, 9), warsaw(SUNDAY + dt.timedelta(days=1), 20)),
        (warsaw(SUNDAY, 23), warsaw(SUNDAY + dt.timedelta(days=1), 9, 59), warsaw(SUNDAY, 20)),
        # 10:00 is not early.
        (warsaw(TUESDAY, 6), warsaw(TUESDAY, 10), warsaw(TUESDAY, 8)),
    ],
)
def test_quiet_hours(due, visit_start, expected):
    assert send_time(due, visit_start, QUIET, WARSAW) == expected


def test_no_quiet_hours_when_they_start_and_end_together():
    settings = settings_with(quiet_hours_start=dt.time(0), quiet_hours_end=dt.time(0))

    assert send_time(warsaw(TUESDAY, 3), warsaw(TUESDAY, 9), settings, WARSAW) == warsaw(TUESDAY, 3)


def test_quiet_hours_follow_the_business_time_zone():
    london = ZoneInfo("Europe/London")
    # 21:30 in Warsaw is 20:30 in London: not quiet there.
    due = warsaw(SUNDAY, 21, 30)

    assert send_time(due, warsaw(TUESDAY, 12), QUIET, london) == due


# --- Creating reminders ------------------------------------------------------------------------


def test_tomorrows_visits_get_exactly_one_reminder_each_at_the_right_time(salon, zofia):
    morning = visit(salon, start=at(10, date=TUESDAY))
    afternoon = visit(salon, salon.ola, start=at(15, date=TUESDAY))

    # 24 h before: the 10:00 visit is due, the 15:00 one is not yet.
    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 9, 55)) == 0
    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10)) == 1
    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10, 5)) == 0
    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 15)) == 1
    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 15, 5)) == 0

    first, second = reminders()
    assert (first.booking, first.channel, first.recipient) == (morning, "sms", "+48601234567")
    assert first.due_at == warsaw(SUNDAY + dt.timedelta(days=1), 10)
    assert first.visit_starts_at == at(10, date=TUESDAY)
    assert first.status == MessageStatus.SCHEDULED
    assert first.text == (
        "Dzien dobry Zofia! Przypominamy o wizycie wt 16.03 o 10:00: Manicure hybrydowy. "
        "Zmiana terminu: 512 000 111. Salon A"
    )
    assert first.parts == 1
    assert second.booking == afternoon


def test_a_night_reminder_for_an_early_visit_goes_the_evening_before(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.reminder_timing = "12h"
    settings.save()
    visit(salon, start=at(9, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 19, 55)) == 0
    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 20)) == 1


def test_a_reminder_due_in_the_night_waits_for_the_morning(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.reminder_timing = "12h"
    settings.save()
    visit(salon, start=at(11, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 23, 5)) == 0
    assert create_due_reminders(warsaw(TUESDAY, 8)) == 1
    assert reminders()[0].due_at == warsaw(TUESDAY, 8)


def test_a_late_reminder_found_in_the_night_waits_for_the_morning(salon, zofia):
    # The app was down at 10:00; at 22:00 the reminder is still due, but not before 8:00.
    visit(salon, start=at(15, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 22)) == 1
    assert reminders()[0].due_at == warsaw(TUESDAY, 8)


def test_no_reminder_in_the_night_before_an_early_visit_when_the_evening_passed(salon, zofia):
    visit(salon, start=at(9, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 22)) == 0


def test_a_visit_booked_less_than_3_hours_before_gets_no_reminder(salon, zofia):
    booking = visit(salon, start=at(12, date=TUESDAY))
    booking.created_at = warsaw(TUESDAY, 9, 30)
    booking.save(update_fields=["created_at"])

    assert create_due_reminders(warsaw(TUESDAY, 10)) == 0


@pytest.mark.parametrize(
    "status",
    [BookingStatus.CANCELLED_CLIENT, BookingStatus.COMPLETED, BookingStatus.NO_SHOW],
)
def test_only_scheduled_and_confirmed_visits_get_reminders(salon, zofia, status):
    visit(salon, start=at(10, date=TUESDAY), status=status)

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10)) == 0


def test_no_reminders_when_they_are_turned_off(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.reminders_enabled = False
    settings.save()
    visit(salon, start=at(10, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10)) == 0


def test_without_sms_the_reminder_goes_by_email(salon, zofia):
    zofia.phone = "+48123123123"
    zofia.save()
    visit(salon, start=at(10, date=TUESDAY))

    create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10))

    reminder = reminders()[0]
    assert (reminder.channel, reminder.recipient) == ("email", "zofia@example.com")
    assert reminder.subject == "Przypomnienie o wizycie wt 16.03 o 10:00"
    assert "Dzień dobry Zofia!" in reminder.text


def test_an_sms_template_turned_off_sends_the_email_instead(salon, zofia):
    template = template_for(salon.tenant, "reminder", "sms")
    template.is_enabled = False
    template.save()
    visit(salon, start=at(10, date=TUESDAY))

    create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10))

    assert reminders()[0].channel == "email"


def test_a_client_who_cannot_get_it_is_logged_once_with_the_reasons(salon):
    visit(salon, start=at(10, date=TUESDAY))

    create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10))
    create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10, 5))

    (reminder,) = reminders()
    assert (reminder.status, reminder.channel) == (MessageStatus.SKIPPED, "sms")
    assert reminder.error == (
        "SMS: Brak zgody na powiadomienia SMS. E-mail: Brak zgody na powiadomienia e-mail."
    )


def test_a_template_with_missing_salon_data_is_skipped_with_the_reason(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.salon_phone = ""
    settings.save()
    visit(salon, start=at(10, date=TUESDAY))

    run_outbox(warsaw(SUNDAY + dt.timedelta(days=1), 10))

    [reminder] = reminders()
    assert reminder.status == MessageStatus.SKIPPED
    assert "SMS: Brak w ustawieniach wiadomości: telefon salonu." in reminder.error
    assert providers.outbox == []


def test_the_email_goes_when_only_the_sms_template_misses_salon_data(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.salon_phone = ""
    settings.save()
    template = template_for(salon.tenant, "reminder", "email")
    template.text = "Dzień dobry {imie}! Przypominamy o wizycie {data} o {godzina}."
    template.save()
    zofia.email = "zofia@example.com"
    zofia.save()
    consent(zofia, ConsentChannel.EMAIL)
    visit(salon, start=at(10, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10)) == 1

    [reminder] = reminders()
    assert (reminder.channel, reminder.status) == ("email", MessageStatus.SCHEDULED)


def test_reminders_by_sms_only_skip_clients_without_sms(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.reminder_channel = "sms"
    settings.save()
    zofia.phone = ""
    zofia.save()
    visit(salon, start=at(10, date=TUESDAY))

    create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10))

    assert reminders()[0].error == "SMS: Brak numeru telefonu."


def test_inactive_businesses_send_nothing(salon, zofia):
    salon.tenant.is_active = False
    salon.tenant.save()
    visit(salon, start=at(10, date=TUESDAY))

    assert create_due_reminders(warsaw(SUNDAY + dt.timedelta(days=1), 10)) == 0


# --- Sending -----------------------------------------------------------------------------------


DUE = warsaw(SUNDAY + dt.timedelta(days=1), 10)


def test_due_reminders_are_sent_and_logged(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))

    assert run_outbox(DUE) == (1, 1)

    reminder = reminders()[0]
    assert reminder.status == MessageStatus.SENT
    assert (reminder.provider_id, reminder.sent_at, reminder.attempts) == ("fake-1", DUE, 1)
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]
    assert providers.outbox[0].idx == reminder.idx
    assert run_outbox(DUE + dt.timedelta(minutes=5)) == (0, 0)


def test_email_reminders_go_through_the_mail_backend(salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.reminder_channel = "email"
    settings.save()
    visit(salon, start=at(10, date=TUESDAY))

    run_outbox(DUE)

    assert [(m.to, m.subject) for m in mail.outbox] == [
        (["zofia@example.com"], "Przypomnienie o wizycie wt 16.03 o 10:00")
    ]
    assert reminders()[0].status == MessageStatus.SENT


def test_a_visit_moved_before_sending_gets_one_reminder_for_the_new_time(salon, zofia):
    booking = visit(salon, start=at(10, date=TUESDAY))
    settings = messaging_settings(salon.tenant)
    settings.quiet_hours_start = settings.quiet_hours_end = dt.time(0)
    settings.save()
    create_due_reminders(DUE)
    item = booking.items.get()
    item.starts_at, item.ends_at = at(11, date=TUESDAY), at(12, date=TUESDAY)
    item.save()

    send_due_messages(DUE + dt.timedelta(minutes=1))
    create_due_reminders(DUE + dt.timedelta(hours=1))
    send_due_messages(DUE + dt.timedelta(hours=1))

    old, new = reminders()
    assert (old.status, old.error) == (MessageStatus.CANCELLED, "Wizyta została przeniesiona.")
    assert (new.status, new.visit_starts_at) == (MessageStatus.SENT, at(11, date=TUESDAY))
    assert "o 11:00" in new.text
    assert len(providers.outbox) == 1


def test_a_visit_cancelled_before_sending_gets_none(salon, zofia):
    booking = visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    booking.status = BookingStatus.CANCELLED_SALON
    booking.save()

    send_due_messages(DUE)

    assert reminders()[0].status == MessageStatus.CANCELLED
    assert providers.outbox == []


def test_consent_withdrawn_before_sending_skips_it(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    consent(zofia, ConsentChannel.SMS, granted=False)

    send_due_messages(DUE)

    reminder = reminders()[0]
    assert (reminder.status, reminder.error) == (
        MessageStatus.SKIPPED,
        "Brak zgody na powiadomienia SMS.",
    )


def test_reminders_turned_off_cancel_the_waiting_ones(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    settings = messaging_settings(salon.tenant)
    settings.reminders_enabled = False
    settings.save()

    send_due_messages(DUE)

    assert reminders()[0].status == MessageStatus.CANCELLED


def test_provider_errors_retry_3_times_then_fail(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    down = FakeSmsProvider(SmsError("SMSAPI: timed out"))

    now = DUE
    for delay in (5, 15, 45):
        send_due_messages(now, down)
        reminder = reminders()[0]
        assert reminder.status == MessageStatus.SCHEDULED
        assert reminder.due_at == now + dt.timedelta(minutes=delay)
        now = reminder.due_at
    send_due_messages(now, down)

    reminder = reminders()[0]
    assert (reminder.status, reminder.attempts) == (MessageStatus.FAILED, 4)
    assert reminder.error == "SMSAPI: timed out"


def test_a_permanent_error_fails_at_once(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)

    send_due_messages(DUE, FakeSmsProvider(SmsError("SMSAPI error 13", code=13, permanent=True)))

    assert (reminders()[0].status, reminders()[0].attempts) == (MessageStatus.FAILED, 1)


def test_a_retry_of_a_message_that_went_out_counts_as_sent(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)

    send_due_messages(DUE, FakeSmsProvider(SmsError("SMSAPI error 53", code=53, permanent=False)))

    assert reminders()[0].status == MessageStatus.SENT


def test_an_unexpected_error_does_not_stop_the_other_messages(salon, zofia, monkeypatch):
    visit(salon, start=at(10, date=TUESDAY))
    visit(salon, salon.ola, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    calls = []

    class Flaky(FakeSmsProvider):
        def send(self, sms):
            calls.append(sms)
            if len(calls) == 1:
                raise RuntimeError("bug")
            return FakeSmsProvider().send(sms)

    send_due_messages(DUE, Flaky())

    assert sorted(r.status for r in reminders()) == [MessageStatus.SCHEDULED, MessageStatus.SENT]


def test_a_claimed_row_is_not_claimed_again(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    visit(salon, salon.ola, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)

    first = claim_due_messages(DUE, limit=1)
    second = claim_due_messages(DUE, limit=5)

    assert len(first) == len(second) == 1
    assert first[0].pk != second[0].pk
    assert claim_due_messages(DUE) == []


def test_a_row_left_sending_by_a_stopped_worker_is_sent_later(salon, zofia):
    visit(salon, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    claim_due_messages(DUE)

    assert send_due_messages(DUE + dt.timedelta(minutes=5)) == 0
    stopped = timezone.now() - dt.timedelta(minutes=11)
    Message.objects.filter(kind="reminder").update(updated_at=stopped)
    assert send_due_messages(DUE + dt.timedelta(minutes=11)) == 1
    assert reminders()[0].status == MessageStatus.SENT
