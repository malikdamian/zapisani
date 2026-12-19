"""The message log and the month's numbers (MSG-6)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingStatus
from bookings.tests.conftest import WARSAW
from clients.models import ConsentChannel
from core.models import Role
from messaging import providers
from messaging.models import Channel, Message, MessageKind, MessageStatus
from messaging.providers import SmsAccount
from sales.tests.conftest import visit

from .conftest import consent

pytestmark = pytest.mark.django_db

LOG = reverse("message-list")
SUMMARY = reverse("messaging-summary")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def zofia(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    return salon.zofia


def message(salon, **fields):
    values = {
        "tenant": salon.tenant,
        "client": salon.zofia,
        "kind": MessageKind.MANUAL,
        "channel": Channel.SMS,
        "status": MessageStatus.SENT,
        "recipient": "+48601234567",
        "text": "Dzien dobry",
        "parts": 1,
    }
    values.update(fields)
    if values["status"] in (MessageStatus.SENT, MessageStatus.DELIVERED):
        values.setdefault("sent_at", values.get("due_at", timezone.now()))
    return Message.objects.create(**values)


def warsaw(day: int, hour: int, month: int = 12) -> dt.datetime:
    return dt.datetime(2026, month, day, hour, tzinfo=WARSAW)


def ids(response):
    assert response.status_code == 200, response.json()
    return [row["id"] for row in response.json()["results"]]


def test_only_people_who_manage_messages_see_the_log(api_client_for, tenant_a):
    assert api_client_for(tenant_a, role=Role.RECEPTION).get(LOG).status_code == 403
    assert api_client_for(tenant_a, role=Role.RECEPTION).get(SUMMARY).status_code == 403
    assert api_client_for(tenant_a, role=Role.MANAGER).get(LOG).status_code == 200


def test_days_are_the_salons_days_and_go_in_time_order(owner, salon):
    # 23:30 in Warsaw on the 21st is still the 21st, although it is the 21st 22:30 in UTC.
    late = message(salon, due_at=warsaw(21, 23) + dt.timedelta(minutes=30))
    early = message(salon, due_at=warsaw(21, 8))
    planned = message(salon, status=MessageStatus.SCHEDULED, due_at=warsaw(21, 12))
    message(salon, due_at=warsaw(22, 0) + dt.timedelta(minutes=10))
    message(salon, due_at=warsaw(20, 23))

    response = owner.get(LOG, {"date_from": "2026-12-21", "date_to": "2026-12-21"})

    assert ids(response) == [early.pk, planned.pk, late.pk]


def test_a_message_counts_on_the_day_it_went(owner, salon):
    # Due on the 20th, but the provider was down until the 21st.
    went = message(salon, due_at=warsaw(20, 20), sent_at=warsaw(21, 9))

    assert ids(owner.get(LOG, {"date_from": "2026-12-21", "date_to": "2026-12-21"})) == [went.pk]
    assert ids(owner.get(LOG, {"date_from": "2026-12-20", "date_to": "2026-12-20"})) == []


def test_filters(owner, salon):
    failed = message(salon, status=MessageStatus.FAILED, kind=MessageKind.REMINDER)
    skipped = message(salon, status=MessageStatus.SKIPPED)
    email = message(salon, channel=Channel.EMAIL, recipient="zofia@example.com")
    other = message(salon, client=salon.iwona)

    assert ids(owner.get(LOG, {"status": ["failed", "skipped"]})) == [failed.pk, skipped.pk]
    assert ids(owner.get(LOG, {"kind": "reminder"})) == [failed.pk]
    assert ids(owner.get(LOG, {"channel": "email"})) == [email.pk]
    assert ids(owner.get(LOG, {"client": salon.iwona.pk})) == [other.pk]
    assert ids(owner.get(LOG, {"search": salon.iwona.last_name.lower()})) == [other.pk]


def test_a_row_says_who_it_was_for_and_who_sent_it(owner, salon):
    message(salon, created_by=owner.user, consent_overridden=True)

    row = owner.get(LOG).json()["results"][0]

    assert row["client"] == {
        "id": salon.zofia.pk,
        "first_name": salon.zofia.first_name,
        "last_name": salon.zofia.last_name,
    }
    assert row["sent_by"] == (owner.user.get_full_name() or owner.user.email)
    assert row["consent_overridden"] is True
    assert row["at"] is not None


def test_a_failed_reminder_shows_the_reason_and_goes_again_to_the_fixed_number(owner, salon, zofia):
    start = timezone.now() + dt.timedelta(days=1)
    booking = visit(salon, start=start)
    failed = message(
        salon,
        booking=booking,
        kind=MessageKind.REMINDER,
        status=MessageStatus.FAILED,
        recipient="+48600000000",
        text="Przypominamy o wizycie",
        error="SMSAPI: numer nieosiagalny",
        attempts=3,
        visit_starts_at=start,
    )
    zofia.phone = "+48601234567"
    zofia.save()

    row = owner.get(reverse("message-detail", args=[failed.pk])).json()
    assert row["error"] == "SMSAPI: numer nieosiagalny"
    response = owner.post(reverse("message-resend", args=[failed.pk]))

    assert response.status_code == 200, response.json()
    assert (response.json()["status"], response.json()["error"]) == ("sent", "")
    assert [(sms.to, sms.text) for sms in providers.outbox] == [
        ("+48601234567", "Przypominamy o wizycie")
    ]
    failed.refresh_from_db()
    assert (failed.recipient, failed.attempts) == ("+48601234567", 1)


def test_a_reminder_for_a_cancelled_visit_does_not_go_again(owner, salon, zofia):
    start = timezone.now() + dt.timedelta(days=1)
    booking = visit(salon, start=start, status=BookingStatus.CANCELLED_CLIENT)
    failed = message(
        salon,
        booking=booking,
        kind=MessageKind.REMINDER,
        status=MessageStatus.FAILED,
        visit_starts_at=start,
    )

    response = owner.post(reverse("message-resend", args=[failed.pk]))

    assert response.json()["status"] == "cancelled"
    assert response.json()["error"] == "Wizyta została odwołana."
    assert providers.outbox == []


def test_a_planned_message_can_go_now(owner, salon, zofia):
    planned = message(
        salon, status=MessageStatus.SCHEDULED, due_at=timezone.now() + dt.timedelta(hours=3)
    )

    response = owner.post(reverse("message-resend", args=[planned.pk]))

    assert response.json()["status"] == "sent"
    assert len(providers.outbox) == 1


@pytest.mark.parametrize("status", ["sent", "delivered", "skipped", "cancelled", "sending"])
def test_only_failed_and_planned_messages_go_again(owner, salon, zofia, status):
    row = message(salon, status=status)

    response = owner.post(reverse("message-resend", args=[row.pk]))

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Teraz można wysłać tylko wiadomość nieudaną albo zaplanowaną."
    )
    assert providers.outbox == []


def test_a_planned_message_can_be_cancelled(owner, salon):
    planned = message(
        salon, status=MessageStatus.SCHEDULED, due_at=timezone.now() + dt.timedelta(hours=3)
    )

    response = owner.post(reverse("message-cancel", args=[planned.pk]))

    assert response.status_code == 200, response.json()
    assert response.json()["status"] == "cancelled"
    assert response.json()["error"].startswith("Anulowane przez: ")
    assert planned.history.count() == 2


@pytest.mark.parametrize("status", ["sent", "failed", "sending"])
def test_only_a_planned_message_can_be_cancelled(owner, salon, status):
    row = message(salon, status=status)

    response = owner.post(reverse("message-cancel", args=[row.pk]))

    assert response.status_code == 400
    assert response.json()["detail"] == "Anulować można tylko zaplanowaną wiadomość."


def test_another_salons_message_cannot_be_touched(api_client_for, tenant_b, salon):
    row = message(salon, status=MessageStatus.FAILED)
    other = api_client_for(tenant_b)

    assert other.post(reverse("message-resend", args=[row.pk])).status_code == 404
    assert other.post(reverse("message-cancel", args=[row.pk])).status_code == 404
    assert other.get(LOG).json()["results"] == []


def test_the_month_in_numbers(owner, salon):
    message(salon, due_at=warsaw(1, 9), parts=2)
    message(salon, due_at=warsaw(31, 22), status=MessageStatus.DELIVERED)
    message(salon, due_at=warsaw(10, 9), parts=None)
    message(salon, channel=Channel.EMAIL, due_at=warsaw(5, 9), parts=None)
    # Not counted: another month, not sent, and failed.
    message(salon, due_at=warsaw(30, 9, month=11))
    message(salon, status=MessageStatus.SCHEDULED, due_at=warsaw(20, 9))
    message(salon, status=MessageStatus.FAILED, due_at=warsaw(20, 9))

    data = owner.get(SUMMARY, {"month": "2026-12"}).json()

    assert data["month"] == "2026-12-01"
    assert (data["sms"], data["sms_parts"], data["sms_cost"]) == (3, 4, "0.64")
    assert data["emails"] == 1


def test_failed_today_and_the_balance(owner, salon, monkeypatch):
    message(salon, status=MessageStatus.FAILED, due_at=timezone.now())
    message(salon, status=MessageStatus.FAILED, due_at=timezone.now() - dt.timedelta(days=2))
    monkeypatch.setattr(
        providers.FakeSmsProvider,
        "account",
        lambda self, sender: SmsAccount(connected=True, balance=Decimal("10.00")),
    )

    data = owner.get(SUMMARY).json()

    assert data["failed_today"] == 1
    assert (data["balance"], data["balance_sms"], data["balance_low"]) == ("10.00", 62, True)
    assert data["sms_mode"] == "test"


def test_no_balance_when_smsapi_does_not_answer(owner):
    data = owner.get(SUMMARY).json()

    assert (data["balance"], data["balance_sms"], data["balance_low"]) == (None, None, False)


def test_a_wrong_month(owner):
    response = owner.get(SUMMARY, {"month": "grudzień"})

    assert response.status_code == 400
    assert response.json()["month"] == "Podaj miesiąc w formacie RRRR-MM."


def test_a_row_links_to_its_visit(owner, salon):
    booking = visit(salon)
    message(salon, booking=booking)

    row = owner.get(LOG).json()["results"][0]

    assert row["booking"] == booking.pk
    assert row["visit_at"] == "2027-03-15T10:00:00+01:00"
