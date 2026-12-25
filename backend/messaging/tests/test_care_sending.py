"""Advice before and after a visit (CARE-2): when it goes, moving, checkout and the visit panel."""

import datetime as dt
import threading

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking, BookingStatus
from bookings.tests.conftest import WARSAW, at
from bookings.tests.test_bookings_api import book, move
from clients.models import ConsentChannel
from core.models import Perm, Role
from messaging import providers
from messaging.care_visits import create_due_care_messages, visit_care
from messaging.models import CareMessage, CareSet, CareSetService, Message, MessageStatus
from messaging.outbox import create_due_reminders, run_outbox, send_due_messages
from messaging.templates import messaging_settings
from sales.models import Sale
from sales.tests.conftest import add_item, link, visit
from sales.tests.test_checkout import checkout, void

from .conftest import consent

pytestmark = pytest.mark.django_db

# The test visits are 10:00-11:00 on Monday 15.03.2027 (``at``).
START, END = at(10), at(11)
LONG_AGO = dt.datetime(2026, 1, 1, 12, tzinfo=WARSAW)
BOOKED = dt.datetime(2027, 1, 10, 12, tzinfo=WARSAW)
# 28 days before the visit at 11:00.
DUE = dt.datetime(2027, 2, 15, 11, tzinfo=WARSAW)
MINUTE, HOUR, DAY = dt.timedelta(minutes=1), dt.timedelta(hours=1), dt.timedelta(days=1)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def zofia(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    return salon.zofia


@pytest.fixture
def care(salon):
    """An approved set for the manicure, on for a long time."""

    def add(*moments, name="Manicure", services=None, since=LONG_AGO, **values):
        care_set = CareSet.objects.create(
            tenant=salon.tenant,
            name=name,
            **({"approved_at": since, "active_since": since} | values),
        )
        for service in services or [salon.manicure]:
            CareSetService.objects.create(care_set=care_set, service=service, added_at=since)
        messages = []
        for moment, number in moments:
            unit = {"before": "days", "after": "hours"}.get(moment)
            messages.append(
                CareMessage.objects.create(
                    tenant=salon.tenant,
                    care_set=care_set,
                    moment=moment,
                    sms_text=f"Rada {moment} {number}. {{salon}}",
                    email_subject="Rada",
                    email_text=f"Długa rada {moment} {number}.",
                    timing_since=since,
                    **({unit: number} if unit else {}),
                )
            )
        return messages

    return add


def booked(salon, when=BOOKED, **fields):
    booking = visit(salon, **fields)
    Booking.objects.filter(pk=booking.pk).update(created_at=when)
    booking.refresh_from_db()
    return booking


def moved(booking, start, when):
    """The visit was moved at ``when``, as ``update_visit`` saves it."""
    booking.items.update(starts_at=start, ends_at=start + HOUR)
    Booking.objects.filter(pk=booking.pk).update(planned_at=when)
    booking.refresh_from_db()


def closed(client, booking, closed_at=END + 5 * MINUTE, **body):
    response = checkout(client, booking, **body)
    assert response.status_code == 201, response.json()
    Sale.objects.filter(pk=response.json()["id"]).update(created_at=closed_at)
    booking.refresh_from_db()
    return response.json()["id"]


def advice():
    return list(Message.objects.filter(kind="care").order_by("pk"))


def panel(client, booking):
    return client.get(reverse("messaging-visit", args=[booking.pk]))


def act(client, booking, message, action):
    url = reverse("messaging-visit-care", args=[booking.pk, message.pk])
    return client.post(url, {"action": action}, format="json")


# --- Days before the visit ---------------------------------------------------------------------


def test_advice_goes_once_at_the_set_hour(salon, zofia, care):
    [message] = care(("before", 28))
    booked(salon)

    created = [create_due_care_messages(now) for now in (DUE - MINUTE, DUE, DUE + 5 * MINUTE)]
    send_due_messages(DUE)

    assert created == [0, 1, 0]
    [row] = advice()
    assert (row.care_message, row.status, row.visit_starts_at) == (
        message,
        MessageStatus.SENT,
        START,
    )
    assert [sms.text for sms in providers.outbox] == ["Rada before 28. Salon A"]


def test_two_services_of_one_set_give_one_message(salon, zofia, care):
    care(("before", 28), services=[salon.manicure, salon.pedicure])
    booking = booked(salon)
    add_item(salon, booking, salon.pedicure, salon.ola, END, "150")

    assert create_due_care_messages(DUE) == 1


def test_two_sets_give_a_message_each(salon, zofia, care):
    care(("before", 28))
    care(("before", 28), name="Pedicure", services=[salon.pedicure])
    booking = booked(salon)
    add_item(salon, booking, salon.pedicure, salon.ola, END, "150")

    assert create_due_care_messages(DUE) == 2


@pytest.mark.parametrize(
    "status", [BookingStatus.CANCELLED_CLIENT, BookingStatus.NO_SHOW, BookingStatus.DELETED]
)
def test_only_planned_visits_get_advice(salon, zofia, care, status):
    care(("before", 28))
    booked(salon, status=status)

    assert create_due_care_messages(DUE) == 0


@pytest.mark.parametrize("values", [{"approved_at": None}, {"is_active": False}])
def test_a_set_not_approved_or_switched_off_sends_nothing(owner, salon, zofia, care, values):
    care(("before", 28), ("with_reminder", 0), ("after", 0), **values)
    booking = booked(salon)

    assert create_due_care_messages(DUE) == 0
    create_due_reminders(START - DAY)
    assert "Rada" not in Message.objects.get(kind="reminder").text
    closed(owner, booking)
    assert create_due_care_messages(END + HOUR) == 0
    assert panel(owner, booking).json()["care"] == []


@pytest.mark.parametrize(
    ("left", "goes"),
    [
        # Booked at least 14 days ahead: half of the 28 days is left.
        (dt.timedelta(days=20), True),
        (dt.timedelta(days=14), True),
        (dt.timedelta(days=14) - MINUTE, False),
        (dt.timedelta(days=6), False),
    ],
)
def test_booked_too_late(salon, zofia, care, left, goes):
    care(("before", 28))
    when = START - left
    booked(salon, when=when)

    early = create_due_care_messages(when + 59 * MINUTE)
    later = create_due_care_messages(when + HOUR)

    assert (early, later) == (0, int(goes))


def test_booked_in_the_evening_waits_for_the_morning(salon, zofia, care):
    care(("before", 28))
    booked(salon, when=dt.datetime(2027, 2, 20, 20, 30, tzinfo=WARSAW))
    morning = dt.datetime(2027, 2, 21, 8, tzinfo=WARSAW)

    assert create_due_care_messages(morning - MINUTE) == 0
    assert create_due_care_messages(morning) == 1


def test_a_message_missed_for_long_is_not_sent(salon, zofia, care):
    care(("before", 28))
    booked(salon)

    assert create_due_care_messages(DUE + DAY + MINUTE) == 0


@pytest.mark.parametrize("changed", ["set", "service", "moment"])
def test_nothing_goes_for_a_moment_before_the_advice_applied(salon, zofia, care, changed):
    care(("before", 28))
    booked(salon)
    later = DUE + 10 * MINUTE
    if changed == "set":
        CareSet.objects.update(active_since=later)
    elif changed == "service":
        CareSetService.objects.update(added_at=later)
    else:
        CareMessage.objects.update(timing_since=later)

    assert create_due_care_messages(later + MINUTE) == 0


def test_advice_without_consent_is_logged_as_skipped(salon, care):
    care(("before", 28))
    booked(salon)

    create_due_care_messages(DUE)

    [row] = advice()
    assert row.status == MessageStatus.SKIPPED
    assert "Brak zgody" in row.error


def test_the_channel_setting_and_the_long_text_of_the_email(salon, zofia, care):
    settings = messaging_settings(salon.tenant)
    settings.care_channel = "email"
    settings.save()
    zofia.email = "zofia@example.com"
    zofia.save()
    consent(zofia, ConsentChannel.EMAIL)
    care(("before", 28))
    booked(salon)

    create_due_care_messages(DUE)

    [row] = advice()
    assert (row.channel, row.subject, row.recipient) == ("email", "Rada", "zofia@example.com")
    assert row.text.startswith("Długa rada before 28.")


def test_missing_salon_data_skips_the_advice(salon, zofia, care):
    [message] = care(("before", 28))
    message.sms_text = "Pytania: {telefon_salonu}"
    message.email_text = "Pytania: {telefon_salonu}"
    message.save()
    settings = messaging_settings(salon.tenant)
    settings.salon_phone = ""
    settings.save()
    booked(salon)

    create_due_care_messages(DUE)

    [row] = advice()
    assert (row.status, "telefon salonu" in row.error) == (MessageStatus.SKIPPED, True)


# --- Moving ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("days", "again"), [(2, False), (3, True), (-1, False)])
def test_a_moved_visit_gets_it_again_only_three_days_later(salon, zofia, care, days, again):
    care(("before", 28))
    booking = booked(salon)
    run_outbox(DUE)

    moved(booking, START + days * DAY, DUE + HOUR)
    for hours in range(2, 24 * 5):
        create_due_care_messages(DUE + hours * HOUR)

    assert len(advice()) == (2 if again else 1)


def test_moving_there_and_back_sends_nothing_new(salon, zofia, care):
    care(("before", 28))
    booking = booked(salon)
    run_outbox(DUE)

    moved(booking, START + 10 * DAY, DUE + HOUR)
    create_due_care_messages(DUE + 2 * HOUR)
    moved(booking, START, DUE + 3 * HOUR)
    for hours in range(4, 48):
        create_due_care_messages(DUE + hours * HOUR)

    assert [row.visit_starts_at for row in advice()] == [START]


def test_a_visit_moved_closer_gets_it_late_while_half_of_the_time_is_left(salon, zofia, care):
    care(("before", 28))
    booking = booked(salon, start=START + 30 * DAY)
    when = START - 20 * DAY
    moved(booking, START, when)

    assert create_due_care_messages(when + HOUR) == 1


def test_moving_through_the_app_cancels_the_waiting_advice(owner, salon, zofia, care):
    [message] = care(("before", 28))
    booking = book(owner, salon).json()
    row = Message.objects.create(
        tenant=salon.tenant,
        client=zofia,
        booking_id=booking["id"],
        kind="care",
        care_message=message,
        channel="sms",
        visit_starts_at=at(10),
    )

    assert move(owner, booking, at(12)).status_code == 200

    row.refresh_from_db()
    assert (row.status, row.error) == (MessageStatus.CANCELLED, "Wizyta została przeniesiona.")
    assert Booking.objects.get().planned_at is not None


def test_a_note_does_not_change_since_when_the_visit_is_planned(owner, salon):
    booking = book(owner, salon).json()

    url = reverse("booking-detail", args=[booking["id"]])
    body = {"version": booking["version"], "note": "Kawa"}
    assert owner.patch(url, body, format="json").status_code == 200

    assert Booking.objects.get().planned_at is None


@pytest.mark.parametrize("change", ["cancelled", "moved", "off", "deleted"])
def test_waiting_advice_is_checked_again_before_it_goes(salon, zofia, care, change):
    care(("before", 28))
    booking = booked(salon)
    create_due_care_messages(DUE)
    if change == "cancelled":
        Booking.objects.update(status=BookingStatus.CANCELLED_CLIENT)
    elif change == "moved":
        booking.items.update(starts_at=START + DAY, ends_at=END + DAY)
    elif change == "off":
        CareSet.objects.update(is_active=False)
    else:
        CareMessage.objects.update(is_archived=True)

    send_due_messages(DUE)

    assert [row.status for row in advice()] == [MessageStatus.CANCELLED]
    assert providers.outbox == []


# --- With the reminder -------------------------------------------------------------------------


def test_the_reminder_carries_the_advice(salon, zofia, care):
    care(("with_reminder", 0))
    care(("with_reminder", 1), name="Pedicure", services=[salon.pedicure])
    booking = booked(salon)
    add_item(salon, booking, salon.pedicure, salon.ola, END, "150")

    create_due_reminders(START - DAY)

    reminder = Message.objects.get(kind="reminder")
    assert reminder.text.endswith(" Rada with_reminder 0. Salon A Rada with_reminder 1. Salon A")
    assert advice() == []


def test_the_reminder_goes_without_advice_that_misses_salon_data(salon, zofia, care):
    [message] = care(("with_reminder", 0))
    message.sms_text = "Opinie: {link_opinii}"
    message.save()
    settings = messaging_settings(salon.tenant)
    settings.review_link = ""
    settings.save()
    booked(salon)

    create_due_reminders(START - DAY)

    reminder = Message.objects.get(kind="reminder")
    assert reminder.status == MessageStatus.SCHEDULED
    assert "Opinie" not in reminder.text


def test_skipped_advice_is_left_out_of_the_reminder(owner, salon, zofia, care):
    [message] = care(("with_reminder", 0))
    booking = booked(salon)

    assert act(owner, booking, message, "skip").status_code == 200
    create_due_reminders(START - DAY)

    assert "Rada" not in Message.objects.get(kind="reminder").text


# --- After the visit ---------------------------------------------------------------------------


def test_after_care_goes_right_after_checkout(owner, salon, zofia, care):
    care(("after", 0))
    booking = booked(salon)
    before = create_due_care_messages(END + HOUR)
    closed(owner, booking)

    created = [create_due_care_messages(END + minutes * MINUTE) for minutes in (4, 5, 10)]

    assert (before, created) == (0, [0, 1, 0])


@pytest.mark.parametrize(
    ("hours", "closed_at", "due"),
    [
        (3, END, END + 3 * HOUR),
        (3, END + 5 * HOUR, END + 5 * HOUR),
        (72, END, END + 72 * HOUR),
        # Closed after 21:00: in the morning.
        (0, at(21, 30), at(8, date=END.date() + DAY)),
    ],
)
def test_when_after_care_goes(owner, salon, zofia, care, hours, closed_at, due):
    care(("after", hours))
    closed(owner, booked(salon), closed_at)

    assert create_due_care_messages(due - MINUTE) == 0
    assert create_due_care_messages(due) == 1


def test_a_visit_closed_a_day_late_gets_no_after_care(owner, salon, zofia, care):
    care(("after", 0))
    closed(owner, booked(salon), END + DAY + MINUTE)

    assert create_due_care_messages(END + DAY + HOUR) == 0


def test_the_thank_you_waits_for_the_next_day(owner, salon, zofia, care):
    care(("after", 0))
    closed(owner, booked(salon))

    run_outbox(END + 5 * MINUTE)
    run_outbox(END + 2 * HOUR)
    assert not Message.objects.filter(kind="after_visit").exists()

    run_outbox(END + DAY)
    assert Message.objects.get(kind="after_visit").status == MessageStatus.SENT


def test_the_thank_you_does_not_wait_when_no_after_care_goes(owner, salon, zofia, care):
    care(("after", 0))
    closed(owner, booked(salon), send_care=False)

    run_outbox(END + 2 * HOUR)

    assert Message.objects.get(kind="after_visit").status == MessageStatus.SENT
    [row] = advice()
    assert (row.status, row.error) == (MessageStatus.SKIPPED, "Odznaczone przy rozliczeniu.")


def test_unticking_after_care_of_a_visit_closed_late_does_not_break_checkout(
    owner, salon, zofia, care
):
    care(("after", 0), ("after", 48))
    yesterday = timezone.now() - 3 * DAY
    booking = booked(salon, start=yesterday, when=yesterday - DAY)

    assert checkout(owner, booking, send_care=False).status_code == 201


def test_a_voided_sale_cancels_after_care_that_waits(owner, salon, zofia, care):
    care(("after", 0), ("after", 48))
    booking = booked(salon)
    sale = closed(owner, booking)
    create_due_care_messages(END + HOUR)

    assert void(owner, sale).status_code == 200
    assert [row.status for row in advice()] == [MessageStatus.CANCELLED]

    closed(owner, booking)
    assert create_due_care_messages(END + HOUR) == 1


def test_after_care_that_went_does_not_go_again_after_a_new_checkout(owner, salon, zofia, care):
    care(("after", 0))
    booking = booked(salon)
    sale = closed(owner, booking)
    run_outbox(END + HOUR)
    void(owner, sale)

    closed(owner, booking)

    assert create_due_care_messages(END + HOUR) == 0
    assert [row.status for row in advice()] == [MessageStatus.SENT]


# --- Checkout ----------------------------------------------------------------------------------


def draft(client, booking):
    return client.get(reverse("sale-draft"), {"booking": booking.pk}).json()


@pytest.fixture
def today(salon):
    """A visit that ended an hour ago."""
    return booked(salon, start=timezone.now() - 2 * HOUR, when=timezone.now() - 3 * DAY)


def test_checkout_offers_after_care_and_says_when_the_thank_you_goes(
    owner, salon, zofia, care, today
):
    settings = messaging_settings(salon.tenant)
    settings.quiet_hours_end = settings.quiet_hours_start
    settings.save()
    care(("after", 0))

    data = draft(owner, today)

    assert (data["send_care"], data["care_problem"]) == (True, "")
    end = today.items.get().ends_at
    assert dt.datetime.fromisoformat(data["after_visit_at"]) == end + 2 * HOUR
    assert dt.datetime.fromisoformat(data["after_visit_at_with_care"]) == end + DAY


def test_checkout_says_why_the_client_cannot_get_after_care(owner, salon, care, today):
    care(("after", 0))

    data = draft(owner, today)

    assert data["send_care"] is True
    assert "Brak zgody" in data["care_problem"]


def test_checkout_without_after_care_offers_nothing(owner, salon, zofia, care, today):
    care(("before", 28))

    assert draft(owner, today)["send_care"] is False


# --- The visit panel ---------------------------------------------------------------------------


def states(booking, now):
    return [(entry.message.moment, entry.state, entry.due_at) for entry in visit_care(booking, now)]


def test_the_panel_lists_all_advice_with_its_time(salon, zofia, care):
    care(("before", 28), ("with_reminder", 0), ("after", 0))
    booking = booked(salon)

    assert states(booking, BOOKED) == [
        ("before", "planned", DUE),
        ("with_reminder", "planned", START - DAY),
        ("after", "planned", None),
    ]
    run_outbox(DUE)
    run_outbox(START - DAY)
    assert [state for _moment, state, _due in states(booking, START - HOUR)] == [
        "went",
        "went",
        "planned",
    ]


def test_the_panel_shows_advice_that_does_not_go_after_a_late_booking(salon, zofia, care):
    care(("before", 28), ("with_reminder", 0))
    when = START - 6 * DAY
    booking = booked(salon, when=when)

    [before, reminder] = visit_care(booking, when)

    assert (before.state, before.text) == ("not_sent", "Rada before 28. Salon A")
    assert before.problem == "Do wizyty zostało za mało czasu na tę wiadomość."
    assert not (before.can_skip or before.can_restore or before.can_send)
    assert reminder.state == "planned"


def test_the_panel_says_why_planned_advice_will_be_skipped(salon, care):
    care(("before", 28))

    [entry] = visit_care(booked(salon), BOOKED)

    assert (entry.state, "Brak zgody" in entry.problem) == ("planned", True)


def test_skip_and_restore(owner, salon, zofia, care):
    [message] = care(("before", 28))
    booking = booked(salon)

    [skipped] = act(owner, booking, message, "skip").json()["care"]
    assert (skipped["state"], skipped["can_restore"]) == ("skipped", True)
    assert create_due_care_messages(DUE) == 0
    assert act(owner, booking, message, "skip").status_code == 400

    [restored] = act(owner, booking, message, "restore").json()["care"]
    assert (restored["state"], restored["can_skip"]) == ("planned", True)
    assert create_due_care_messages(DUE) == 1
    assert act(owner, booking, message, "restore").status_code == 400


def test_a_skip_stays_after_a_small_move(owner, salon, zofia, care):
    [message] = care(("before", 28))
    booking = booked(salon)
    act(owner, booking, message, "skip")

    moved(booking, START + DAY, BOOKED + DAY)

    assert create_due_care_messages(DUE + DAY) == 0


def test_send_now_sends_after_care_skipped_at_checkout(owner, salon, zofia, care):
    [message] = care(("after", 0))
    booking = booked(salon)
    closed(owner, booking, send_care=False)

    response = act(owner, booking, message, "send")
    send_due_messages()

    assert response.status_code == 200, response.json()
    assert [row.status for row in advice()] == [MessageStatus.SENT]
    assert act(owner, booking, message, "send").status_code == 400


def test_send_now_is_only_for_after_care_of_a_closed_visit(owner, salon, zofia, care):
    [before, after] = care(("before", 28), ("after", 0))
    booking = booked(salon)

    assert act(owner, booking, before, "send").status_code == 400
    assert act(owner, booking, after, "send").status_code == 400


def test_send_now_needs_consent(owner, salon, care):
    [message] = care(("after", 0))
    booking = booked(salon)
    closed(owner, booking)

    assert "Brak zgody" in act(owner, booking, message, "send").json()["detail"]


def test_advice_that_does_not_belong_to_the_visit_cannot_be_skipped(owner, salon, zofia, care):
    [message] = care(("before", 28), name="Pedicure", services=[salon.pedicure])

    assert act(owner, booked(salon), message, "skip").status_code == 400


def test_who_may_see_and_change_the_advice(
    api_client_for, tenant_a, tenant_b, salon, zofia, care, owner
):
    [message] = care(("before", 28))
    booking = booked(salon, person=salon.ola)
    calendar_only = api_client_for(tenant_a, role=Role.STAFF)
    link(calendar_only, salon.ola)
    own_visits = api_client_for(
        tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_ALL_BOOKINGS, Perm.MANAGE_OWN_BOOKINGS]
    )
    link(own_visits, salon.ania)

    assert panel(calendar_only, booking).status_code == 403
    assert act(calendar_only, booking, message, "skip").status_code == 403
    assert act(own_visits, booking, message, "skip").status_code == 403
    assert act(api_client_for(tenant_b), booking, message, "skip").status_code == 404
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    assert act(reception, booking, message, "skip").status_code == 200


def test_a_care_message_of_another_business_is_not_found(owner, tenant_b, salon, zofia, care):
    care(("before", 28))
    foreign_set = CareSet.objects.create(tenant=tenant_b, name="B")
    foreign = CareMessage.objects.create(
        tenant=tenant_b,
        care_set=foreign_set,
        moment="after",
        hours=0,
        sms_text="x",
        email_text="x",
    )

    assert act(owner, booked(salon), foreign, "skip").status_code == 404


# --- Two runs at once --------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_two_runs_at_once_create_one_message(salon, zofia, care):
    care(("before", 28))
    booked(salon)
    ready, created = threading.Barrier(2), []

    def run():
        try:
            ready.wait(timeout=10)
            created.append(create_due_care_messages(DUE))
        finally:
            connection.close()

    runs = [threading.Thread(target=run) for _ in range(2)]
    for one in runs:
        one.start()
    for one in runs:
        one.join()

    assert sorted(created) == [0, 1]
    assert len(advice()) == 1


# --- The visit form ----------------------------------------------------------------------------


def told(client, salon, start, booking=None, service=None, with_client=True):
    body = {
        "items": [
            {
                "service": (service or salon.manicure).pk,
                "staff_member": salon.ania.pk,
                "starts_at": start.isoformat(),
            }
        ],
        "booking": booking.pk if booking else None,
        "client": salon.zofia.pk if with_client else None,
    }
    response = client.post(reverse("booking-check"), body, format="json")
    assert response.status_code == 200, response.json()
    return [(row["text"], row["problem"]) for row in response.json()["advice"]]


SOON = "Do wizyty zostało za mało czasu na tę wiadomość."


def test_the_form_shows_advice_that_will_not_go(owner, salon, zofia, care):
    care(("before", 28), ("with_reminder", 0), ("after", 0))
    now = timezone.now()

    assert told(owner, salon, now + 6 * DAY) == [("Rada before 28. Salon A", SOON)]
    assert told(owner, salon, now + 20 * DAY) == []
    assert told(owner, salon, now - DAY) == []
    assert told(owner, salon, now + 6 * DAY, service=salon.pedicure) == []


def test_the_form_shows_advice_the_client_cannot_get(owner, salon, care):
    care(("before", 28), ("with_reminder", 0))

    rows = told(owner, salon, timezone.now() + 40 * DAY)

    assert [text for text, _problem in rows] == [
        "Rada before 28. Salon A",
        "Rada with_reminder 0. Salon A",
    ]
    assert all("Brak zgody" in problem for _text, problem in rows)


def test_the_form_shows_advice_before_a_client_is_chosen(owner, salon, care):
    [message] = care(("before", 28))
    message.sms_text = "{imie}, od dziś bez opalania."
    message.save()

    rows = told(owner, salon, timezone.now() + 6 * DAY, with_client=False)

    assert rows == [("od dziś bez opalania.", SOON)]


def test_the_form_of_a_changed_visit(owner, salon, zofia, care):
    [message] = care(("before", 28))
    start = timezone.now() + 6 * DAY
    booking = booked(salon, start=start, when=timezone.now())

    # The visit panel already shows it for the present time.
    assert told(owner, salon, start, booking) == []
    assert told(owner, salon, start + DAY, booking) == [("Rada before 28. Salon A", SOON)]
    Message.objects.create(
        tenant=salon.tenant,
        client=zofia,
        booking=booking,
        kind="care",
        care_message=message,
        channel="sms",
        status=MessageStatus.SENT,
        visit_starts_at=start,
    )
    assert told(owner, salon, start + DAY, booking) == []


def test_checkout_of_an_old_visit_offers_neither_message(owner, salon, zofia, care):
    care(("after", 0))
    old = booked(salon, start=timezone.now() - 3 * DAY, when=timezone.now() - 9 * DAY)

    data = draft(owner, old)

    assert (data["send_care"], data["send_after_visit"]) == (False, False)
