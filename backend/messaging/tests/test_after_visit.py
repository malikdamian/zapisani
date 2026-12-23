"""The message after a visit (MSG-4): when it goes, checkout, the visit panel and voiding."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingStatus
from bookings.tests.conftest import WARSAW, at
from clients.models import ConsentChannel
from core.models import Perm, Role
from messaging import providers
from messaging.after_visit import (
    create_due_after_visit_messages,
    limit_reason,
    planned,
    planned_time,
)
from messaging.models import Message, MessageStatus, MessagingSettings
from messaging.outbox import run_outbox, send_due_messages
from messaging.templates import messaging_settings, template_for
from sales.models import Sale
from sales.tests.conftest import visit
from sales.tests.test_checkout import checkout, void

from .conftest import consent

pytestmark = pytest.mark.django_db

# The test visits are 10:00-11:00 on Monday 15.03.2027 (``at``).
END = at(11)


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
def review(salon):
    settings = messaging_settings(salon.tenant)
    settings.review_link = "g.page/r/demo/review"
    settings.save()
    return settings


def closed(client, salon, closed_at=END + dt.timedelta(minutes=5), **visit_fields):
    """A visit closed through checkout at ``closed_at``."""
    booking = visit(salon, **visit_fields)
    response = checkout(client, booking)
    assert response.status_code == 201, response.json()
    Sale.objects.filter(pk=response.json()["id"]).update(created_at=closed_at)
    booking.refresh_from_db()
    return booking


def thanks():
    return list(Message.objects.filter(kind="after_visit").order_by("pk"))


def settings_with(**fields):
    return MessagingSettings(**fields)


# --- When --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "hours", "checkout_at", "expected"),
    [
        ("off", 2, END, None),
        ("after_checkout", 2, END + dt.timedelta(minutes=30), END + dt.timedelta(minutes=30)),
        ("hours_after", 2, END + dt.timedelta(minutes=5), END + dt.timedelta(hours=2)),
        ("hours_after", 5, END, END + dt.timedelta(hours=5)),
        # Closed after the planned time: right after the checkout.
        ("hours_after", 2, END + dt.timedelta(hours=3), END + dt.timedelta(hours=3)),
        # Planned in the quiet hours: 8:00 the next morning.
        ("hours_after", 12, END, at(8, date=END.date() + dt.timedelta(days=1))),
        # Closed more than a day after the visit (e.g. in bulk): none.
        ("hours_after", 2, END + dt.timedelta(hours=25), None),
    ],
)
def test_when_the_message_after_a_visit_goes(mode, hours, checkout_at, expected):
    settings = settings_with(after_visit_mode=mode, after_visit_hours=hours)

    assert planned_time(END, checkout_at, settings, WARSAW) == expected


# --- The beat task -----------------------------------------------------------------------------


def test_a_closed_visit_gets_the_thank_you_two_hours_after_its_end(owner, salon, zofia, review):
    closed(owner, salon)
    due = END + dt.timedelta(hours=2)

    early = create_due_after_visit_messages(due - dt.timedelta(minutes=1))
    on_time = create_due_after_visit_messages(due)
    again = create_due_after_visit_messages(due + dt.timedelta(minutes=5))
    send_due_messages(due)

    assert (early, on_time, again) == (0, 1, 0)
    [message] = thanks()
    assert (message.status, message.channel, message.recipient) == (
        MessageStatus.SENT,
        "sms",
        "+48601234567",
    )
    assert "g.page/r/demo/review" in message.text
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]


def test_run_outbox_creates_the_thank_you(owner, salon, zofia, review):
    closed(owner, salon)

    assert run_outbox(END + dt.timedelta(hours=2)) == (1, 1)


@pytest.mark.parametrize("mode", ["off", "after_checkout"])
def test_the_mode_decides(owner, salon, zofia, mode):
    settings = messaging_settings(salon.tenant)
    settings.after_visit_mode = mode
    settings.save()
    closed(owner, salon, closed_at=END + dt.timedelta(minutes=5))

    created = create_due_after_visit_messages(END + dt.timedelta(minutes=5))

    assert created == (1 if mode == "after_checkout" else 0)


def test_only_a_visit_closed_through_checkout_gets_one(owner, salon, zofia):
    visit(salon, status=BookingStatus.COMPLETED)

    assert create_due_after_visit_messages(END + dt.timedelta(hours=2)) == 0


def test_no_thank_you_when_its_template_is_off(owner, salon, zofia):
    template = template_for(salon.tenant, "after_visit", "sms")
    template.is_enabled = False
    template.save()
    closed(owner, salon)

    assert create_due_after_visit_messages(END + dt.timedelta(hours=2)) == 0


def test_no_consent_is_logged_as_skipped(owner, salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    closed(owner, salon)

    create_due_after_visit_messages(END + dt.timedelta(hours=2))

    [message] = thanks()
    assert (message.status, message.error) == (
        MessageStatus.SKIPPED,
        "SMS: Brak zgody na powiadomienia SMS.",
    )


def test_at_most_one_thank_you_in_the_set_days(owner, salon, zofia):
    ten_days = dt.timedelta(days=10)
    earlier = closed(owner, salon, closed_at=END - ten_days, start=at(10) - ten_days)
    create_due_after_visit_messages(END - ten_days + dt.timedelta(hours=2))
    Message.objects.filter(booking=earlier).update(status=MessageStatus.SENT)
    closed(owner, salon)

    create_due_after_visit_messages(END + dt.timedelta(hours=2))

    latest = thanks()[-1]
    assert (latest.status, latest.error) == (
        MessageStatus.SKIPPED,
        "Klientka dostała wiadomość po wizycie w ciągu ostatnich 30 dni.",
    )


def test_no_limit_of_days_when_it_is_zero(owner, salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.after_visit_min_days = 0
    settings.save()
    ten_days = dt.timedelta(days=10)
    earlier = closed(owner, salon, closed_at=END - ten_days, start=at(10) - ten_days)
    create_due_after_visit_messages(END - ten_days + dt.timedelta(hours=2))
    Message.objects.filter(booking=earlier).update(status=MessageStatus.SENT)
    closed(owner, salon)

    create_due_after_visit_messages(END + dt.timedelta(hours=2))

    assert thanks()[-1].status == MessageStatus.SCHEDULED


def test_a_thank_you_that_could_not_go_for_a_day_is_dropped(owner, salon, zofia):
    closed(owner, salon)

    assert create_due_after_visit_messages(END + dt.timedelta(hours=27)) == 0


def test_a_voided_sale_cancels_the_waiting_thank_you(owner, salon, zofia):
    booking = closed(owner, salon)
    create_due_after_visit_messages(END + dt.timedelta(hours=2))
    sale = Sale.objects.get(booking=booking)

    void(owner, sale.pk)

    [message] = thanks()
    assert (message.status, message.error) == (
        MessageStatus.CANCELLED,
        "Rozliczenie zostało unieważnione.",
    )


def test_a_row_for_a_visit_that_is_not_closed_any_more_is_cancelled(owner, salon, zofia):
    booking = closed(owner, salon)
    create_due_after_visit_messages(END + dt.timedelta(hours=2))
    Sale.objects.filter(booking=booking).update(is_voided=True)

    send_due_messages(END + dt.timedelta(hours=2))

    [message] = thanks()
    assert (message.status, message.error) == (
        MessageStatus.CANCELLED,
        "Wizyta nie jest już rozliczona.",
    )
    assert providers.outbox == []


def test_a_visit_closed_again_after_a_void_gets_no_second_thank_you(owner, salon, zofia):
    booking = closed(owner, salon)
    create_due_after_visit_messages(END + dt.timedelta(hours=2))
    send_due_messages(END + dt.timedelta(hours=2))
    void(owner, Sale.objects.get(booking=booking).pk)
    closed_again = checkout(owner, booking)
    Sale.objects.filter(pk=closed_again.json()["id"]).update(created_at=END + dt.timedelta(hours=3))

    assert create_due_after_visit_messages(END + dt.timedelta(hours=3)) == 0
    assert [message.status for message in thanks()] == [MessageStatus.SENT]


# --- Checkout ----------------------------------------------------------------------------------


def draft(client, booking):
    return client.get(reverse("sale-draft"), {"booking": booking.pk}).json()


def test_checkout_offers_the_thank_you_when_the_mode_is_on(owner, salon):
    booking = visit(salon)

    on = draft(owner, booking)["send_after_visit"]
    settings = messaging_settings(salon.tenant)
    settings.after_visit_mode = "off"
    settings.save()
    off = draft(owner, booking)["send_after_visit"]

    assert (on, off) == (True, False)


def test_checkout_says_why_the_client_gets_no_thank_you(owner, salon, zofia):
    booking = visit(salon)
    ready = draft(owner, booking)

    consent(zofia, "sms", granted=False)
    refused = draft(owner, booking)
    zofia.phone = ""
    zofia.save()
    no_phone = draft(owner, booking)

    assert (ready["send_after_visit"], ready["after_visit_problem"]) == (True, "")
    assert refused["send_after_visit"] is True
    assert refused["after_visit_problem"]
    assert no_phone["after_visit_problem"]


def test_checkout_says_that_the_client_got_a_thank_you_lately(owner, salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.after_visit_min_days = 30
    settings.save()
    earlier = visit(salon)
    checkout(owner, earlier)
    assert act(owner, earlier, True).status_code == 200

    body = draft(owner, visit(salon, start=at(14)))

    assert body["after_visit_problem"] == limit_reason(settings)


def test_unticked_at_checkout_the_visit_gets_no_thank_you(owner, salon, zofia):
    booking = visit(salon)

    response = checkout(owner, booking, send_after_visit=False)
    Sale.objects.filter(booking=booking).update(created_at=END)

    assert response.status_code == 201
    assert create_due_after_visit_messages(END + dt.timedelta(hours=2)) == 0
    [message] = thanks()
    assert (message.status, message.error) == (
        MessageStatus.SKIPPED,
        "Odznaczone przy rozliczeniu.",
    )


# --- The visit panel ---------------------------------------------------------------------------


def panel(client, booking):
    return client.get(reverse("messaging-visit", kwargs={"booking_id": booking.pk}))


def act(client, booking, send):
    url = reverse("messaging-visit-after-visit", kwargs={"booking_id": booking.pk})
    return client.post(url, {"send": send}, format="json")


def test_the_panel_shows_the_planned_thank_you(owner, salon, zofia):
    booking = closed(owner, salon)

    data = planned(booking, now=END + dt.timedelta(minutes=10))
    assert data is not None

    assert (data.due_at, data.channel, data.problem) == (END + dt.timedelta(hours=2), "sms", "")


def test_the_panel_says_why_a_thank_you_will_be_skipped(owner, salon):
    booking = closed(owner, salon)

    data = planned(booking, now=END + dt.timedelta(minutes=10))
    assert data is not None

    assert data.problem == "SMS: Brak zgody na powiadomienia SMS."


def test_skipping_in_the_panel_stops_the_thank_you(owner, salon, zofia):
    booking = closed(owner, salon)

    response = act(owner, booking, send=False)

    assert response.status_code == 200
    assert response.json()["after_visit"] is None
    assert [(m["status"], m["error"]) for m in response.json()["messages"]] == [
        ("skipped", "Pominięte ręcznie.")
    ]
    assert create_due_after_visit_messages(END + dt.timedelta(hours=2)) == 0
    assert act(owner, booking, send=False).json() == {
        "detail": "Ta wizyta nie ma wiadomości po wizycie do pominięcia."
    }


def test_send_now_from_the_panel(owner, salon, zofia, review):
    booking = closed(owner, salon)

    response = act(owner, booking, send=True)
    send_due_messages(timezone.now())

    assert response.status_code == 200
    assert [m["status"] for m in response.json()["messages"]] == ["scheduled"]
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]
    assert act(owner, booking, send=True).json() == {
        "detail": "Ta wizyta dostała już wiadomość po wizycie."
    }


def test_send_now_after_skipping_and_with_the_mode_off(owner, salon, zofia):
    settings = messaging_settings(salon.tenant)
    settings.after_visit_mode = "off"
    settings.save()
    booking = closed(owner, salon)

    offered = panel(owner, booking).json()["after_visit"]
    act(owner, booking, send=False)
    response = act(owner, booking, send=True)

    assert offered == {"due_at": None, "channel": "sms", "problem": ""}
    assert [(m["status"], m["error"]) for m in response.json()["messages"]] == [("scheduled", "")]


def test_a_thank_you_skipped_without_the_review_link_goes_once_it_is_set(
    owner, salon, zofia, review
):
    review.review_link = ""
    review.save()
    booking = closed(owner, salon)
    create_due_after_visit_messages(END + dt.timedelta(hours=2))
    [message] = thanks()
    assert message.status == MessageStatus.SKIPPED
    assert "link do opinii Google" in message.error
    assert act(owner, booking, send=True).status_code == 400

    review.review_link = "g.page/r/new"
    review.save()
    assert act(owner, booking, send=True).status_code == 200

    message.refresh_from_db()
    assert message.status == MessageStatus.SCHEDULED
    assert "g.page/r/new" in message.text


def test_send_now_needs_consent_and_a_closed_visit(owner, salon):
    no_consent = closed(owner, salon)
    open_visit = visit(salon, start=at(13))

    assert act(owner, no_consent, send=True).json() == {
        "detail": "SMS: Brak zgody na powiadomienia SMS."
    }
    assert act(owner, open_visit, send=True).json() == {
        "detail": "Wiadomość po wizycie dostaje tylko rozliczona wizyta."
    }


def test_who_sees_the_visit_sees_the_messages_but_only_who_can_change_it_acts(
    owner, api_client_for, tenant_a, salon, zofia
):
    booking = closed(owner, salon, person=salon.ola)
    viewer = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_ALL_BOOKINGS])
    books = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_OWN_BOOKINGS])

    assert panel(viewer, booking).status_code == 200
    assert panel(books, booking).status_code == 404
    assert panel(api_client_for(tenant_a, role=Role.STAFF), booking).status_code == 403
    assert act(viewer, booking, send=False).status_code == 403
    assert (
        act(api_client_for(tenant_a, role=Role.RECEPTION), booking, send=False).status_code == 200
    )
