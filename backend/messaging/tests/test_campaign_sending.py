"""Confirming, sending and stopping an SMS campaign (CMP-2)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from bookings.tests.conftest import WARSAW, at
from clients.merge import merge_clients
from clients.models import Client, ConsentPurpose
from core.models import Role
from messaging import providers
from messaging.campaign_sending import CampaignChanged, confirm_campaign, stop_campaign
from messaging.models import (
    AudienceMode,
    Campaign,
    CampaignStatus,
    Message,
    MessageKind,
    MessageStatus,
)
from messaging.outbox import claim_due_messages, send_due_messages, send_message
from messaging.providers import FakeSmsProvider, SmsAccount, SmsError
from messaging.templates import messaging_settings
from sales.tests.conftest import visit

from .conftest import consent

pytestmark = pytest.mark.django_db

NOON = at(12)


def night(hour, minute=0):
    return dt.datetime(2027, 3, 15, hour, minute, tzinfo=WARSAW)


def url(campaign, action):
    return reverse(f"campaign-{action}", kwargs={"pk": campaign.pk})


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def clients(salon):
    """Three clients who agreed to promotions."""
    made = []
    for number, name in enumerate(("Anna", "Beata", "Celina")):
        client = Client.objects.create(
            tenant=salon.tenant, first_name=name, last_name=name, phone=f"+4860000000{number}"
        )
        consent(client, "sms", purpose=ConsentPurpose.MARKETING)
        made.append(client)
    return made


@pytest.fixture
def draft(salon):
    return Campaign.objects.create(
        tenant=salon.tenant, name="Laser", text="Cześć {imie}! Laser -20%."
    )


@pytest.fixture
def confirmed(draft, clients, owner):
    return confirm_campaign(draft, owner.user, 3, NOON)


def statuses(campaign):
    rows = Message.objects.filter(campaign=campaign)
    return dict(rows.values_list("client__first_name", "status"))


def errors(raised):
    """Field: its message, from a caught ValidationError."""
    return {field: str(messages[0]) for field, messages in raised.value.detail.items()}


def message_of(client):
    return Message.objects.get(client=client, kind=MessageKind.CAMPAIGN)


@pytest.fixture
def daytime(salon):
    """The API reads the real clock, so the quiet hours are turned off."""
    settings = messaging_settings(salon.tenant)
    settings.quiet_hours_start = settings.quiet_hours_end = dt.time(0)
    settings.save()


# --- Confirming ---


def test_confirming_creates_one_message_per_client(confirmed, clients, owner):
    messages = list(Message.objects.filter(campaign=confirmed).order_by("client__first_name"))

    assert [message.client for message in messages] == clients
    first = messages[0]
    assert first.text == "Czesc Anna! Laser -20%.\nRezygnacja: 512 000 111"
    assert (first.kind, first.channel, first.status) == ("campaign", "sms", "scheduled")
    assert (first.recipient, first.due_at, first.parts) == ("+48600000000", NOON, 1)
    assert first.created_by == owner.user
    assert first.history.count() == 1
    assert (confirmed.status, confirmed.estimated_parts) == (CampaignStatus.CONFIRMED, 3)
    assert (confirmed.confirmed_by, confirmed.confirmed_at) == (owner.user, NOON)


def test_the_api_confirms_a_campaign(owner, draft, clients, daytime):
    response = owner.post(url(draft, "confirm"), {"recipients": 3}, format="json")

    assert response.status_code == 200, response.json()
    assert response.json()["status"] == "confirmed"
    assert response.json()["estimated_parts"] == 3
    assert Message.objects.filter(campaign=draft).count() == 3


def test_another_number_of_clients_answers_409_with_the_new_numbers(owner, draft, clients, daytime):
    consent(clients[0], "sms", granted=False, purpose=ConsentPurpose.MARKETING)

    response = owner.post(url(draft, "confirm"), {"recipients": 3}, format="json")

    assert response.status_code == 409
    assert response.json()["receiving"] == 2
    draft.refresh_from_db()
    assert draft.status == CampaignStatus.DRAFT
    assert not Message.objects.exists()


def test_confirming_twice_creates_no_second_set(owner, draft, clients, daytime):
    first = owner.post(url(draft, "confirm"), {"recipients": 3}, format="json")
    second = owner.post(url(draft, "confirm"), {"recipients": 3}, format="json")

    assert (first.status_code, second.status_code) == (200, 400)
    assert second.json() == {"detail": "Ta promocja nie jest już szkicem."}
    assert Message.objects.count() == 3


def test_a_stale_draft_cannot_be_confirmed_again(draft, clients, owner):
    stale = Campaign.objects.get(pk=draft.pk)
    confirm_campaign(draft, owner.user, 3, NOON)

    with pytest.raises(ValidationError, match="nie jest już szkicem"):
        confirm_campaign(stale, owner.user, 3, NOON)
    assert Message.objects.count() == 3


def test_a_second_campaign_finds_the_clients_of_the_first(confirmed, salon, owner):
    second = Campaign.objects.create(tenant=salon.tenant, name="Brwi", text="Brwi -10%")

    with pytest.raises(CampaignChanged) as changed:
        confirm_campaign(second, owner.user, 3, NOON)
    assert changed.value.plan.left_out == {"recent_campaign": 3, "no_consent": 2}


@pytest.mark.parametrize(
    ("fields", "field", "message"),
    [
        ({"text": "  "}, "text", "Wpisz treść wiadomości."),
        ({"send_at": NOON - dt.timedelta(minutes=1)}, "send_at", "już minął"),
        ({"send_at": night(22)}, "send_at", "wt 16.03, 8:00"),
        ({"send_at": night(7) + dt.timedelta(days=1)}, "send_at", "wt 16.03, 8:00"),
    ],
)
def test_what_blocks_confirming(draft, clients, owner, fields, field, message):
    for name, value in fields.items():
        setattr(draft, name, value)
    draft.save()

    with pytest.raises(ValidationError) as error:
        confirm_campaign(draft, owner.user, 3, NOON)
    assert message in errors(error)[field]
    assert not Message.objects.exists()


def test_sending_now_in_the_quiet_hours_gives_the_next_time(draft, clients, owner):
    with pytest.raises(ValidationError) as error:
        confirm_campaign(draft, owner.user, 3, night(21, 30))
    assert "wt 16.03, 8:00" in errors(error)["send_at"]


def test_without_the_salon_phone_nothing_goes(draft, clients, owner):
    settings = messaging_settings(draft.tenant)
    settings.salon_phone = ""
    settings.save()

    with pytest.raises(ValidationError) as error:
        confirm_campaign(draft, owner.user, 3, NOON)
    assert list(errors(error)) == ["text"]


def test_a_campaign_needs_someone_to_get_it(draft, owner):
    with pytest.raises(ValidationError, match="Nikt nie dostanie"):
        confirm_campaign(draft, owner.user, 0, NOON)


@pytest.mark.parametrize(
    ("balance", "blocked"), [(Decimal("0.47"), True), (Decimal("0.48"), False), (None, False)]
)
def test_the_balance_has_to_cover_the_price(draft, clients, owner, monkeypatch, balance, blocked):
    account = SmsAccount(connected=balance is not None, balance=balance)
    monkeypatch.setattr(FakeSmsProvider, "account", lambda self, sender: account)

    if blocked:
        with pytest.raises(ValidationError, match="Brakuje 0,01 zł"):
            confirm_campaign(draft, owner.user, 3, NOON)
        assert not Message.objects.exists()
    else:
        confirm_campaign(draft, owner.user, 3, NOON)
        assert Message.objects.count() == 3


# --- Sending ---


def test_a_planned_campaign_goes_at_its_time(draft, clients, owner):
    draft.send_at = NOON + dt.timedelta(hours=3)
    draft.save()
    confirm_campaign(draft, owner.user, 3, NOON)

    assert send_due_messages(NOON + dt.timedelta(hours=2)) == 0
    assert send_due_messages(NOON + dt.timedelta(hours=3)) == 3
    assert {sms.to for sms in providers.outbox} == {client.phone for client in clients}


def test_a_consent_withdrawn_after_confirming_stops_the_sms(confirmed, clients):
    consent(clients[0], "sms", granted=False, purpose=ConsentPurpose.MARKETING)
    # The notification consent does not replace it.
    consent(clients[0], "sms")

    send_due_messages(NOON)

    assert statuses(confirmed) == {"Anna": "skipped", "Beata": "sent", "Celina": "sent"}
    assert message_of(clients[0]).error == "Brak zgody marketingowej."


def test_an_archived_client_gets_nothing(confirmed, clients):
    clients[1].is_archived = True
    clients[1].save()

    send_due_messages(NOON)

    assert statuses(confirmed)["Beata"] == "skipped"
    assert len(providers.outbox) == 2


def test_a_phone_changed_to_a_shared_one_gets_one_sms(confirmed, clients):
    clients[2].phone = clients[0].phone
    clients[2].save()

    send_due_messages(NOON)

    assert statuses(confirmed) == {"Anna": "sent", "Beata": "sent", "Celina": "skipped"}


def test_messages_about_visits_go_first(confirmed, salon, clients):
    booking = visit(salon, client=clients[0], start=at(16))
    reminder = Message.objects.create(
        tenant=salon.tenant,
        client=clients[0],
        booking=booking,
        kind=MessageKind.REMINDER,
        channel="sms",
        due_at=NOON + dt.timedelta(minutes=1),
    )

    later = NOON + dt.timedelta(minutes=5)
    assert claim_due_messages(later, limit=1) == [reminder]
    assert {row.kind for row in claim_due_messages(later)} == {"campaign"}


def test_what_reaches_the_quiet_hours_goes_in_the_morning(confirmed, clients):
    assert send_due_messages(night(21)) == 3

    assert providers.outbox == []
    message = message_of(clients[0])
    assert (message.status, message.attempts) == (MessageStatus.SCHEDULED, 0)
    assert message.due_at == night(8) + dt.timedelta(days=1)

    send_due_messages(message.due_at)
    assert len(providers.outbox) == 3


def test_a_retry_waits_for_the_morning(confirmed, clients):
    down = FakeSmsProvider(SmsError("SMSAPI: timeout"))
    send_due_messages(night(20, 58), down)
    assert message_of(clients[0]).due_at == night(21, 3)

    send_due_messages(night(21, 5))

    assert providers.outbox == []
    assert message_of(clients[0]).due_at == night(8) + dt.timedelta(days=1)


# --- Stopping ---


def test_stopping_halfway_keeps_the_sent_ones(confirmed, clients, owner):
    first = message_of(clients[0])
    first.status, first.sent_at = MessageStatus.SENT, NOON
    first.save()

    response = owner.post(url(confirmed, "stop"))

    assert response.status_code == 200, response.json()
    assert response.json()["status"] == "stopped"
    assert statuses(confirmed) == {"Anna": "sent", "Beata": "cancelled", "Celina": "cancelled"}
    assert send_due_messages(NOON) == 0


def test_a_message_already_taken_by_the_outbox_does_not_go_after_stopping(
    confirmed, clients, owner
):
    taken = claim_due_messages(NOON, limit=1)[0]
    stop_campaign(confirmed, owner.user)

    send_message(taken, FakeSmsProvider(), NOON)

    assert providers.outbox == []
    assert set(statuses(confirmed).values()) == {"cancelled"}


def test_nothing_to_stop(owner, draft, confirmed):
    send_due_messages(NOON)
    again = Campaign.objects.create(tenant=draft.tenant, name="Szkic")

    for campaign in (confirmed, again):
        response = owner.post(url(campaign, "stop"))
        assert response.status_code == 400
        assert response.json() == {"detail": "Nie ma już czego zatrzymać."}


# --- Test SMS ---


def test_a_test_sms_is_marked_and_not_in_the_results(owner, draft):
    response = owner.post(url(draft, "test"), {"phone": "601 234 567"}, format="json")

    assert response.status_code == 200, response.json()
    text = "TEST: Czesc Natalia! Laser -20%.\nRezygnacja: 512 000 111"
    assert response.json() == {"to": "+48601234567", "text": text}
    assert [(sms.to, sms.text) for sms in providers.outbox] == [("+48601234567", text)]
    assert not Message.objects.exists()


def test_a_test_sms_needs_a_phone_and_a_text(owner, draft):
    no_phone = owner.post(url(draft, "test"), {"phone": "12"}, format="json")
    draft.text = ""
    draft.save()
    no_text = owner.post(url(draft, "test"), {"phone": "601234567"}, format="json")

    assert (no_phone.status_code, no_text.status_code) == (400, 400)
    assert (list(no_phone.json()), list(no_text.json())) == (["phone"], ["text"])


# --- Merging and permissions ---


def test_merging_two_recipients_sends_one_sms(confirmed, clients):
    kept, merged = clients[0], clients[1]
    merge_clients(kept, merged, [])

    send_due_messages(NOON)

    assert Message.objects.get(client=merged).status == MessageStatus.CANCELLED
    assert message_of(kept).status == MessageStatus.SENT
    assert len(providers.outbox) == 2


def test_merging_a_recipient_moves_her_message(confirmed, clients, salon):
    merge_clients(salon.zofia, clients[0], ["phone"])

    send_due_messages(NOON)

    moved = message_of(salon.zofia)
    assert (moved.status, moved.recipient) == (MessageStatus.SENT, "+48600000000")


def test_sending_needs_manage_messaging(api_client_for, tenant_a, draft):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)

    for action in ("confirm", "stop", "test"):
        assert reception.post(url(draft, action), {}, format="json").status_code == 403


def test_picked_clients_with_a_recent_campaign_get_the_next_one(confirmed, clients, salon, owner):
    second = Campaign.objects.create(
        tenant=salon.tenant, name="VIP", text="Tylko dla Ciebie", audience_mode=AudienceMode.PICKED
    )
    second.picked_clients.add(clients[0])

    confirm_campaign(second, owner.user, 1, NOON)

    assert Message.objects.filter(client=clients[0], kind=MessageKind.CAMPAIGN).count() == 2
