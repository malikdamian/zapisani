"""Messages when the salon moves or cancels a visit (MSG-5)."""

import datetime as dt

import pytest
from django.utils import timezone

from bookings.models import Booking
from bookings.tests.conftest import WARSAW, at
from bookings.tests.test_bookings_api import book, detail, move
from clients.models import ConsentChannel
from messaging import providers
from messaging.models import Message, MessageStatus
from messaging.outbox import send_due_messages
from messaging.templates import messaging_settings
from messaging.visit_changes import soon

from .conftest import consent

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture(autouse=True)
def _no_quiet_hours(salon):
    """The tests send "now", which may be at night; the quiet hours have their own test."""
    settings = messaging_settings(salon.tenant)
    settings.quiet_hours_start = settings.quiet_hours_end = dt.time(0)
    settings.save()


@pytest.fixture
def zofia(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    return salon.zofia


def reminded(booking_data, start=None):
    """The reminder for the visit's time went out."""
    booking = Booking.objects.get(pk=booking_data["id"])
    return Message.objects.create(
        tenant=booking.tenant,
        client=booking.client,
        booking=booking,
        kind="reminder",
        channel="sms",
        status=MessageStatus.SENT,
        recipient="+48601234567",
        text="Przypomnienie",
        due_at=timezone.now() - dt.timedelta(hours=1),
        visit_starts_at=start or at(10),
    )


def kind(name):
    return list(Message.objects.filter(kind=name).order_by("pk"))


def fresh(owner, booking):
    return owner.get(detail(booking["id"])).json()


def cancel(owner, booking, reason, notify=True):
    body = {
        "version": booking["version"],
        "status": "cancelled_client" if reason == "client" else "cancelled_salon",
        "cancel_reason": reason,
        "notify_client": notify,
    }
    return owner.post(detail(booking["id"], "booking-set-status"), body, format="json")


# --- Moved -------------------------------------------------------------------------------------


def test_moving_a_reminded_visit_sends_one_change_message(owner, salon, zofia):
    booking = book(owner, salon).json()
    reminded(booking)

    response = move(owner, booking, at(12))
    send_due_messages(timezone.now() + dt.timedelta(minutes=1))
    waiting = [message.status for message in kind("moved")]
    send_due_messages(timezone.now() + dt.timedelta(minutes=3))

    assert response.status_code == 200, response.json()
    assert waiting == [MessageStatus.SCHEDULED]
    [message] = kind("moved")
    assert (message.status, message.visit_starts_at) == (MessageStatus.SENT, at(12))
    assert "12:00" in message.text
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]


def test_undoing_the_move_within_two_minutes_sends_none(owner, salon, zofia):
    booking = book(owner, salon).json()
    reminded(booking)
    move(owner, booking, at(12))

    back = move(owner, fresh(owner, booking), at(10))
    send_due_messages(timezone.now() + dt.timedelta(minutes=3))

    assert back.status_code == 200, back.json()
    assert [(m.status, m.error) for m in kind("moved")] == [
        (MessageStatus.CANCELLED, "Wizyta została zmieniona ponownie.")
    ]
    assert providers.outbox == []


def test_moving_twice_sends_only_the_last_time(owner, salon, zofia):
    booking = book(owner, salon).json()
    reminded(booking)
    move(owner, booking, at(12))

    move(owner, fresh(owner, booking), at(13))
    send_due_messages(timezone.now() + dt.timedelta(minutes=3))

    assert [(m.status, m.visit_starts_at) for m in kind("moved")] == [
        (MessageStatus.CANCELLED, at(12)),
        (MessageStatus.SENT, at(13)),
    ]


def test_no_change_message_when_no_reminder_went(owner, salon, zofia):
    booking = book(owner, salon).json()

    move(owner, booking, at(12))

    assert kind("moved") == []


def test_no_change_message_for_a_change_without_a_new_time(owner, salon, zofia):
    booking = book(owner, salon).json()
    reminded(booking)

    owner.patch(detail(booking["id"]), {"version": booking["version"], "note": "Czerwony"})

    assert kind("moved") == []


def test_a_change_message_waits_for_a_visit_cancelled_meanwhile(owner, salon, zofia):
    booking = book(owner, salon).json()
    reminded(booking)
    move(owner, booking, at(12))

    cancel(owner, fresh(owner, booking), "client")
    send_due_messages(timezone.now() + dt.timedelta(minutes=3))

    assert [(m.status, m.error) for m in kind("moved")] == [
        (MessageStatus.CANCELLED, "Wizyta została odwołana.")
    ]


def test_the_change_message_follows_its_channel_setting(owner, salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.moved_channel = "email"
    settings.save()
    booking = book(owner, salon).json()
    reminded(booking)

    move(owner, booking, at(12))

    [message] = kind("moved")
    assert (message.channel, message.status, message.error) == (
        "email",
        MessageStatus.SKIPPED,
        "E-mail: Brak zgody na powiadomienia e-mail.",
    )


# --- Cancelled by the salon --------------------------------------------------------------------


def test_cancelling_by_the_salon_notifies_the_client(owner, salon, zofia):
    booking = book(owner, salon).json()

    response = cancel(owner, booking, "salon")
    send_due_messages(timezone.now())

    assert response.status_code == 200, response.json()
    [message] = kind("cancelled")
    assert (message.status, message.visit_starts_at) == (MessageStatus.SENT, at(10))
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]


def test_unticked_or_by_the_client_sends_nothing(owner, salon, zofia):
    unticked = book(owner, salon).json()
    by_client = book(owner, salon, start=at(12)).json()

    cancel(owner, unticked, "salon", notify=False)
    cancel(owner, by_client, "client")

    assert kind("cancelled") == []


def test_a_visit_restored_before_the_message_went_gets_none(owner, salon, zofia):
    booking = book(owner, salon).json()
    cancel(owner, booking, "salon")
    restored = owner.post(
        detail(booking["id"], "booking-set-status"),
        {"version": fresh(owner, booking)["version"], "status": "scheduled"},
        format="json",
    )

    send_due_messages(timezone.now())

    assert restored.status_code == 200, restored.json()
    assert [(m.status, m.error) for m in kind("cancelled")] == [
        (MessageStatus.CANCELLED, "Wizyta została przywrócona.")
    ]


# --- Quiet hours -------------------------------------------------------------------------------


def test_a_message_in_the_quiet_hours_waits_unless_the_visit_comes_first(salon):
    settings = messaging_settings(salon.tenant)
    settings.quiet_hours_start, settings.quiet_hours_end = dt.time(21), dt.time(8)
    settings.save()
    booking = Booking(tenant=salon.tenant)
    night = dt.datetime(2027, 3, 14, 23, 0, tzinfo=WARSAW)
    morning = dt.datetime(2027, 3, 15, 8, 0, tzinfo=WARSAW)

    assert soon(night, at(10), booking) == morning
    # The visit starts before the quiet hours end: it cannot wait.
    assert soon(night, at(7, 30), booking) == night
