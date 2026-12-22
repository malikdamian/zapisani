"""The SMS with a freed time for a waiting client (WL-4)."""

import datetime as dt

import pytest
from django.urls import reverse

from bookings.models import WaitlistContact, WaitlistEntry, WaitlistStatus
from bookings.tests.conftest import at
from clients.models import ConsentChannel
from core.models import Perm, Role
from finance.recurring import tenant_today
from messaging import providers
from messaging.models import Message, MessageStatus
from messaging.providers import SmsError
from messaging.templates import messaging_settings
from sales.tests.conftest import visit

from .conftest import consent

pytestmark = pytest.mark.django_db

SEND = reverse("messaging-send")
PREVIEW = reverse("messaging-send-preview")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def entry(salon):
    salon.zofia.first_name = "Zofia"
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    today = tenant_today(salon.tenant)
    return WaitlistEntry.objects.create(
        tenant=salon.tenant,
        client=salon.zofia,
        service=salon.manicure,
        date_from=today,
        date_to=today + dt.timedelta(days=28),
    )


def body(entry, salon, start=None, **fields):
    offer = {
        "entry": entry.pk,
        "staff_member": salon.ania.pk,
        "starts_at": (start or at(15)).isoformat(),
    }
    return {"channel": "sms", "offer": offer} | fields


def test_the_template_is_filled_in_with_the_offered_time(owner, salon, entry):
    response = owner.post(PREVIEW, body(entry, salon, template="freed_time"), format="json")

    data = response.json()
    assert response.status_code == 200, data
    assert data["text"].startswith(
        f"Zofia, zwolnił się termin: pon 15.03 o 15:00, {salon.manicure.name}."
    )
    assert (data["to"], data["problem"], data["sms"]["parts"]) == ("+48601234567", "", 1)


def test_without_a_salon_phone_it_goes_only_with_a_typed_number(owner, salon, entry):
    settings = messaging_settings(salon.tenant)
    settings.salon_phone = ""
    settings.save()

    data = owner.post(PREVIEW, body(entry, salon, template="freed_time"), format="json").json()
    assert data["text"].endswith("prosimy o telefon: {telefon_salonu}.")
    assert data["empty_variables"] == ["telefon_salonu"]
    refused = owner.post(SEND, body(entry, salon, text=data["text"]), format="json")
    assert refused.status_code == 400
    assert refused.json() == {"text": ["Brak w ustawieniach wiadomości: telefon salonu."]}
    assert not providers.outbox and not WaitlistContact.objects.exists()

    typed = data["text"].replace("{telefon_salonu}", "512 000 333")
    data = owner.post(PREVIEW, body(entry, salon, text=typed), format="json").json()
    assert data["empty_variables"] == []
    assert owner.post(SEND, body(entry, salon, text=typed), format="json").status_code == 201
    assert providers.outbox[0].text.endswith("prosimy o telefon: 512 000 333.")


def test_sending_notes_the_offer_on_the_entry(owner, salon, entry):
    text = "{data} {godzina} {usluga} {pracownica}"

    response = owner.post(SEND, body(entry, salon, text=text), format="json")

    assert response.status_code == 201, response.json()
    assert [sms.to for sms in providers.outbox] == ["+48601234567"]
    assert f"15.03 15:00 {salon.manicure.name}" in providers.outbox[0].text
    assert providers.outbox[0].text.endswith(salon.ania.first_name)
    message = Message.objects.get()
    assert (message.client, message.booking, message.kind) == (salon.zofia, None, "manual")
    last = owner.get(reverse("waitlist-list")).json()[0]["last_contact"]
    assert (last["result"], last["message"], last["message_status"], last["staff_member"]) == (
        "offered",
        message.pk,
        "sent",
        salon.ania.pk,
    )
    assert WaitlistContact.objects.get().starts_at == at(15)
    card = owner.get(reverse("messaging-client", args=[salon.zofia.pk])).json()
    assert [row["id"] for row in card["messages"]] == [message.pk]


def test_the_entry_shows_what_happened_to_the_message(owner, salon, entry, monkeypatch):
    def fail(self, sms):
        raise SmsError("SMSAPI: timed out")

    monkeypatch.setattr(providers.FakeSmsProvider, "send", fail)
    owner.post(SEND, body(entry, salon, text="Hej"), format="json")
    url = reverse("waitlist-detail", args=[entry.pk])

    assert owner.get(url).json()["last_contact"]["message_status"] == "scheduled"

    message = Message.objects.get()
    message.status = MessageStatus.FAILED
    message.save()
    assert owner.get(url).json()["last_contact"]["message_status"] == "failed"


def test_a_call_has_no_message_status(owner, entry):
    url = reverse("waitlist-contacts", args=[entry.pk])

    response = owner.post(url, {"result": "no_answer"}, format="json")

    assert response.json()["last_contact"]["message_status"] is None


def test_without_consent_nothing_is_sent_or_noted(owner, salon, entry):
    consent(salon.zofia, ConsentChannel.SMS, granted=False)

    preview = owner.post(PREVIEW, body(entry, salon, text="Hej"), format="json").json()
    response = owner.post(SEND, body(entry, salon, text="Hej"), format="json")

    assert (preview["problem"], preview["consent_missing"]) == (
        "Brak zgody na powiadomienia SMS.",
        True,
    )
    assert response.status_code == 400
    assert not Message.objects.exists()
    assert not WaitlistContact.objects.exists()


def test_an_entry_off_the_list_and_a_past_time_are_refused(owner, salon, entry):
    past = owner.post(
        SEND, body(entry, salon, start=at(15) - dt.timedelta(days=700), text="Hej"), format="json"
    )
    entry.status = WaitlistStatus.CLOSED
    entry.save()
    closed = owner.post(SEND, body(entry, salon, text="Hej"), format="json")

    assert (past.status_code, past.json()) == (400, {"offer": ["Ten termin już minął."]})
    assert (closed.status_code, list(closed.json())) == (400, ["offer"])
    assert not Message.objects.exists()
    assert providers.outbox == []


def test_an_offer_is_not_about_a_visit_and_has_no_email_template(owner, salon, entry):
    both = owner.post(SEND, body(entry, salon, text="Hej", booking=visit(salon).pk), format="json")
    email = owner.post(
        PREVIEW, body(entry, salon, template="freed_time", channel="email"), format="json"
    )

    assert (both.status_code, list(both.json())) == (400, ["offer"])
    assert (email.status_code, list(email.json())) == (400, ["template"])


@pytest.mark.parametrize(
    ("permissions", "status"),
    [
        ([Perm.MANAGE_OWN_BOOKINGS], 201),
        ([Perm.MANAGE_ALL_BOOKINGS], 201),
        ([Perm.MANAGE_CLIENTS], 403),
    ],
)
def test_whoever_uses_the_waitlist_may_send_it(
    api_client_for, tenant_a, salon, entry, permissions, status
):
    api = api_client_for(tenant_a, role=Role.STAFF, permissions=permissions)

    preview = api.post(PREVIEW, body(entry, salon, text="Hej"), format="json")
    response = api.post(SEND, body(entry, salon, text="Hej"), format="json")

    assert response.status_code == status
    assert preview.status_code == (200 if status == 201 else 403)


def test_another_salons_entry_cannot_be_used(api_client_for, tenant_b, salon, entry):
    response = api_client_for(tenant_b).post(SEND, body(entry, salon, text="Hej"), format="json")

    assert response.status_code == 400
    assert set(response.json()["offer"]) == {"entry", "staff_member"}
    assert not Message.objects.exists()
