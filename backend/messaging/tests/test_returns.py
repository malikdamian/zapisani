"""The SMS "Czas na kolejną wizytę" (RET-5)."""

import datetime as dt
import threading

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking, BookingStatus, ReturnDecision, WaitlistEntry
from bookings.returns import due_clients
from clients.models import Client, ConsentPurpose
from core.models import Perm, Role
from messaging import providers
from messaging.campaigns import Audience, LeftOut, plan_campaign
from messaging.models import (
    AudienceMode,
    Message,
    MessageKind,
    MessageStatus,
    MessageTemplate,
)
from messaging.outbox import run_outbox, send_due_messages
from messaging.returns import Results, create_due_return_messages, results, sms_states
from messaging.templates import messaging_settings
from sales.tests.conftest import at, visit

from .conftest import consent

pytestmark = pytest.mark.django_db

VISIT_DAY = dt.date(2027, 3, 1)
# Three weeks later is 22 March; the SMS goes 7 days before.
SEND_DAY = dt.date(2027, 3, 15)
DUE = at(11, date=SEND_DAY)
SUMMARY = "messaging-returns-summary"


@pytest.fixture(autouse=True)
def _switched_on(salon):
    change(salon, return_enabled=True)
    salon.manicure.return_weeks = 3
    salon.manicure.save()
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, "sms", purpose=ConsentPurpose.MARKETING)


@pytest.fixture
def now(monkeypatch):
    """Sets the clock; the API reads it."""

    def set_to(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment.astimezone(dt.UTC))

    set_to(DUE)
    return set_to


def change(salon, **fields):
    settings = messaging_settings(salon.tenant)
    for name, value in fields.items():
        setattr(settings, name, value)
    settings.save()


def done(salon, day=VISIT_DAY, hour=10, **fields):
    start = at(hour, date=day)
    booking = visit(salon, start=start, status=BookingStatus.COMPLETED, **fields)
    # Written down before it took place, not at the time of the test.
    Booking.objects.filter(pk=booking.pk).update(created_at=start)
    return booking


def promotion(client, sent_at):
    return Message.objects.create(
        tenant=client.tenant,
        client=client,
        kind=MessageKind.CAMPAIGN,
        channel="sms",
        status=MessageStatus.SENT,
        sent_at=sent_at,
        due_at=sent_at,
    )


def returns():
    return Message.objects.filter(kind=MessageKind.RETURN_VISIT)


# --- Creating ------------------------------------------------------------------------------------


def test_it_goes_a_week_before_the_date_with_the_line_about_resigning(salon):
    booking = done(salon)

    assert run_outbox(DUE - dt.timedelta(minutes=5)) == (0, 0)
    assert run_outbox(DUE) == (1, 1)
    assert run_outbox(DUE + dt.timedelta(minutes=5)) == (0, 0)

    message = returns().get()
    assert (message.booking, message.status) == (booking, MessageStatus.SENT)
    assert message.text == (
        f"Zofia, zbliza sie czas na kolejna wizyte: Manicure hybrydowy. "
        f"Zapraszamy do zapisow! {salon.tenant.name}\nRezygnacja: 512 000 111"
    )
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]


def test_it_is_off_until_someone_switches_it_on(salon):
    done(salon)
    change(salon, return_enabled=False)

    assert create_due_return_messages(DUE) == 0


@pytest.mark.parametrize(("days", "created"), [(2, 1), (3, 0)])
def test_nothing_is_created_3_days_after_its_time(salon, days, created):
    done(salon)

    assert create_due_return_messages(DUE + dt.timedelta(days=days)) == created


def test_it_never_goes_earlier_than_halfway_to_the_date(salon):
    done(salon)
    change(salon, return_lead_days=28)

    # Half of 21 days is 10.5.
    assert create_due_return_messages(at(11, date=dt.date(2027, 3, 11))) == 0
    assert create_due_return_messages(at(11, date=dt.date(2027, 3, 12))) == 1


def test_clients_who_cannot_get_it_are_not_logged(salon):
    done(salon)
    consent(salon.zofia, "sms", granted=False, purpose=ConsentPurpose.MARKETING)
    consent(salon.zofia, "sms")
    assert create_due_return_messages(DUE) == 0

    consent(salon.zofia, "sms", purpose=ConsentPurpose.MARKETING)
    Client.objects.filter(pk=salon.zofia.pk).update(phone="")
    assert create_due_return_messages(DUE) == 0
    assert not Message.objects.exists()


def test_without_a_salon_phone_or_with_the_template_off_nothing_goes(salon):
    done(salon)
    change(salon, salon_phone="")
    assert create_due_return_messages(DUE) == 0

    change(salon, salon_phone="512 000 111")
    MessageTemplate.objects.filter(kind=MessageKind.RETURN_VISIT).update(is_enabled=False)
    assert create_due_return_messages(DUE) == 0


def test_in_the_quiet_hours_it_waits_for_the_morning(salon):
    done(salon)
    change(salon, return_send_time=dt.time(22))

    night = at(22, date=SEND_DAY)
    assert run_outbox(night) == (1, 0)
    assert returns().get().due_at == at(8, date=SEND_DAY + dt.timedelta(days=1))


# --- The shared limit ----------------------------------------------------------------------------


@pytest.mark.parametrize(("days_ago", "created"), [(13, 0), (14, 1)])
def test_a_recent_campaign_stops_it(salon, days_ago, created):
    done(salon)
    promotion(salon.zofia, DUE - dt.timedelta(days=days_ago))

    assert create_due_return_messages(DUE) == created


@pytest.mark.parametrize(("days", "left_out"), [(13, True), (14, False)])
def test_it_leaves_her_out_of_a_campaign(salon, days, left_out):
    done(salon)
    run_outbox(DUE)

    later = DUE + dt.timedelta(days=days)
    plan = plan_campaign(salon.tenant, Audience(AudienceMode.FILTERS), "x", now=later)

    expected = {LeftOut.RECENT_CAMPAIGN: 1} if left_out else {}
    assert plan.left_out.get(LeftOut.RECENT_CAMPAIGN) == expected.get(LeftOut.RECENT_CAMPAIGN)
    assert (salon.zofia in [planned.client for planned in plan.receiving]) is not left_out


# --- Checked again before sending ----------------------------------------------------------------


def withdraw_consent(salon, booking):
    consent(salon.zofia, "sms", granted=False, purpose=ConsentPurpose.MARKETING)


def book(salon, booking):
    visit(salon, start=at(12, date=SEND_DAY + dt.timedelta(days=5)))


def wait(salon, booking):
    WaitlistEntry.objects.create(
        tenant=salon.tenant,
        client=salon.zofia,
        service=salon.manicure,
        date_from=SEND_DAY,
        date_to=SEND_DAY + dt.timedelta(days=28),
    )


def hide(salon, booking):
    ReturnDecision.objects.create(tenant=salon.tenant, booking=booking)


def reopen(salon, booking):
    booking.status = BookingStatus.CANCELLED_CLIENT
    booking.save()


def archive(salon, booking):
    salon.zofia.is_archived = True
    salon.zofia.save()


def drop_interval(salon, booking):
    salon.manicure.return_weeks = None
    salon.manicure.save()


@pytest.mark.parametrize(
    ("happens", "reason"),
    [
        (withdraw_consent, "Brak zgody marketingowej."),
        (book, "Klientka ma umówioną wizytę."),
        (wait, "Klientka jest na liście oczekujących."),
        (hide, "Klientka została ukryta na liście."),
        (reopen, "Wizyta nie jest już rozliczona."),
        (archive, "Klientka jest w archiwum."),
        (drop_interval, "Termin kolejnej wizyty nie jest już aktualny."),
    ],
)
def test_it_is_skipped_when_something_changed_before_sending(salon, happens, reason):
    booking = done(salon)
    create_due_return_messages(DUE)

    happens(salon, booking)
    send_due_messages(DUE)

    message = returns().get()
    assert message.status == MessageStatus.SKIPPED
    assert message.error == reason
    assert providers.outbox == []


def test_switching_it_off_stops_the_waiting_ones(salon):
    done(salon)
    create_due_return_messages(DUE)
    change(salon, return_enabled=False)

    send_due_messages(DUE)
    assert returns().get().status == MessageStatus.CANCELLED


def test_messages_about_visits_go_first(salon):
    done(salon)
    create_due_return_messages(DUE)
    consent(salon.zofia, "sms")
    Message.objects.create(
        tenant=salon.tenant,
        client=salon.zofia,
        kind=MessageKind.MANUAL,
        channel="sms",
        text="Pierwsza",
        due_at=DUE,
    )

    send_due_messages(DUE)
    assert [sms.text.split(",")[0] for sms in providers.outbox] == ["Pierwsza", "Zofia"]


def test_a_retry_keeps_the_quiet_hours(salon):
    done(salon)
    create_due_return_messages(DUE)
    returns().update(due_at=at(21, date=SEND_DAY), attempts=1)

    send_due_messages(at(21, date=SEND_DAY))
    message = returns().get()
    assert message.status == MessageStatus.SCHEDULED
    assert message.due_at == at(8, date=SEND_DAY + dt.timedelta(days=1))


# --- By hand -------------------------------------------------------------------------------------


@pytest.fixture
def owner(now, api_client_for, tenant_a):
    # After the clock is set, or the login would have expired.
    return api_client_for(tenant_a)


def url(client):
    return reverse("messaging-return", args=[client.pk])


def test_by_hand_the_limit_only_warns_and_the_visit_has_one_message(owner, salon, now):
    done(salon)
    change(salon, return_enabled=False)
    promoted = promotion(salon.zofia, DUE - dt.timedelta(days=2))

    preview = owner.get(url(salon.zofia)).json()
    assert preview["text"].endswith("\nRezygnacja: 512 000 111")
    assert (preview["to"], preview["problem"]) == ("+48601234567", "")
    assert dt.datetime.fromisoformat(preview["recent_promotion_at"]) == promoted.sent_at
    assert (preview["goes_at"], preview["sms"]["parts"]) == (None, 1)

    response = owner.post(url(salon.zofia))
    assert response.status_code == 201, response.json()
    assert response.json()["status"] == "sent"
    assert len(providers.outbox) == 1

    again = owner.post(url(salon.zofia))
    assert again.status_code == 400
    assert again.json()["detail"] == "Ta klientka dostała już ten SMS."
    change(salon, return_enabled=True, campaign_min_days=0)
    assert create_due_return_messages(DUE) == 0


def test_by_hand_the_consent_is_still_needed(owner, salon, now):
    done(salon)
    withdraw_consent(salon, None)

    preview = owner.get(url(salon.zofia)).json()
    assert (preview["to"], preview["problem"]) == ("", "Brak zgody marketingowej.")
    assert owner.post(url(salon.zofia)).status_code == 400
    assert not returns().exists()


def test_by_hand_in_the_quiet_hours_it_goes_in_the_morning(owner, salon, now):
    done(salon)
    night = at(22, date=SEND_DAY)
    now(night)
    morning = at(8, date=SEND_DAY + dt.timedelta(days=1))

    preview = owner.get(url(salon.zofia)).json()
    assert dt.datetime.fromisoformat(preview["goes_at"]) == morning
    assert owner.post(url(salon.zofia)).json()["status"] == "scheduled"
    assert returns().get().due_at == morning
    assert providers.outbox == []


def test_by_hand_a_skipped_one_goes_again(owner, salon, now):
    booking = done(salon)
    create_due_return_messages(DUE)
    returns().update(status=MessageStatus.SKIPPED, error="Brak zgody marketingowej.")

    assert owner.post(url(salon.zofia)).status_code == 201
    message = returns().get()
    assert (message.booking, message.status, message.error) == (booking, MessageStatus.SENT, "")


def test_by_hand_only_to_clients_of_the_list(owner, salon, now):
    assert owner.get(url(salon.zofia)).status_code == 400
    assert owner.post(url(salon.zofia)).status_code == 400


def test_sending_needs_manage_all_bookings_and_the_same_salon(
    now, api_client_for, tenant_a, tenant_b, salon
):
    done(salon)
    allowed = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_ALL_BOOKINGS])
    refused = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_MESSAGING])
    stranger = api_client_for(tenant_b)

    assert refused.get(url(salon.zofia)).status_code == 403
    assert refused.post(url(salon.zofia)).status_code == 403
    assert refused.get(reverse(SUMMARY)).status_code == 403
    assert stranger.get(url(salon.zofia)).status_code == 404
    assert stranger.post(url(salon.zofia)).status_code == 404
    assert allowed.post(url(salon.zofia)).status_code == 201
    assert allowed.get(reverse(SUMMARY)).json() == {"sent": 1, "booked": 0}
    assert stranger.get(reverse(SUMMARY)).json() == {"sent": 0, "booked": 0}


# --- The list and the numbers --------------------------------------------------------------------


def state(salon, moment):
    return sms_states(salon.tenant, due_clients(salon.tenant, moment), moment)[salon.zofia.pk]


def test_the_list_says_what_happens_to_the_sms(salon):
    done(salon)
    morning = at(9, date=SEND_DAY)
    planned = state(salon, morning)
    assert (planned.state, planned.at) == ("planned", DUE)

    change(salon, return_enabled=False)
    assert state(salon, morning).state == "available"

    change(salon, return_enabled=True)
    create_due_return_messages(DUE)
    assert state(salon, DUE).state == "scheduled"
    send_due_messages(DUE)
    sent = state(salon, DUE + dt.timedelta(days=1))
    assert (sent.state, sent.at) == ("sent", DUE)


def test_the_numbers_of_30_days_count_a_client_once(salon, now):
    done(salon)
    run_outbox(DUE)
    now(DUE + dt.timedelta(days=3))
    visit(salon, start=at(10, date=SEND_DAY + dt.timedelta(days=5)))
    visit(salon, start=at(10, date=SEND_DAY + dt.timedelta(days=9)))

    assert results(salon.tenant, DUE + dt.timedelta(days=30)) == Results(sent=1, booked=1)
    assert results(salon.tenant, DUE + dt.timedelta(days=31)) == Results(sent=0, booked=0)


# --- The template --------------------------------------------------------------------------------


def test_its_template_has_fewer_variables_and_a_fixed_last_line(owner, salon):
    templates = owner.get(reverse("message-template-list")).json()
    [template] = [item for item in templates if item["kind"] == "return_visit"]
    assert template["channel"] == "sms"
    assert "Rezygnacja" not in template["text"]

    link = reverse("message-template-detail", args=[template["id"]])
    refused = owner.patch(link, {"text": "{imie} {godzina}"}, format="json")
    assert refused.status_code == 400

    preview = owner.post(
        reverse("message-template-preview"),
        {"kind": "return_visit", "channel": "sms", "text": "{imie}: {usluga}"},
        format="json",
    ).json()
    assert preview["sample"]["text"] == "Natalia: manicure hybrydowy\nRezygnacja: 512 000 111"
    assert " i " not in preview["longest"]["text"].split("\n")[0]


def test_a_manual_message_cannot_start_from_it(owner, salon):
    response = owner.post(
        reverse("messaging-send-preview"),
        {"client": salon.zofia.pk, "channel": "sms", "template": "return_visit"},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db(transaction=True)
def test_two_runs_at_once_create_one_message(salon):
    done(salon)
    created = []
    barrier = threading.Barrier(2)

    def run():
        try:
            barrier.wait(timeout=10)
            created.append(create_due_return_messages(DUE))
        finally:
            connection.close()

    workers = [threading.Thread(target=run) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    assert sorted(created) == [0, 1]
    assert returns().count() == 1
