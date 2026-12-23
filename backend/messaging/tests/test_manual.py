"""Manual messages from a visit or a client card, and a client's messages (MSG-5)."""

import pytest
from django.core import mail
from django.urls import reverse

from clients.models import ConsentChannel
from core.models import Perm, Role
from messaging import providers
from messaging.models import Message, MessageStatus
from messaging.providers import SmsError
from sales.tests.conftest import visit

from .conftest import consent

pytestmark = pytest.mark.django_db

SEND = reverse("messaging-send")
PREVIEW = reverse("messaging-send-preview")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def zofia(salon):
    salon.zofia.first_name = "Zofia"
    salon.zofia.phone = "+48601234567"
    salon.zofia.email = "zofia@example.com"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    return salon.zofia


def test_a_template_filled_in_for_the_visit(owner, salon, zofia):
    booking = visit(salon)

    response = owner.post(
        PREVIEW,
        {"booking": booking.pk, "channel": "sms", "template": "confirmation"},
        format="json",
    )

    data = response.json()
    assert response.status_code == 200, data
    assert data["text"].startswith("Zofia, potwierdzamy")
    assert "pon 15.03" in data["text"]
    assert (data["to"], data["problem"], data["consent_missing"]) == ("+48601234567", "", False)
    assert data["sms"]["parts"] == 1


def test_a_visit_template_without_a_visit_cannot_go_with_empty_variables(owner, zofia):
    body = {"client": zofia.pk, "channel": "sms"}

    data = owner.post(PREVIEW, body | {"template": "confirmation"}, format="json").json()

    assert data["empty_variables"] == ["data", "godzina", "usluga"]
    assert "wizytę {data} o {godzina}: {usluga}" in data["text"]
    response = owner.post(SEND, body | {"text": data["text"]}, format="json")
    assert response.status_code == 400
    assert response.json() == {"text": ["Uzupełnij w treści: {data}, {godzina}, {usluga}."]}
    assert not Message.objects.exists()


def test_the_counter_shows_what_goes_out(owner, salon, zofia):
    response = owner.post(
        PREVIEW,
        {"client": zofia.pk, "channel": "sms", "text": "Mamy opóźnienie, {imie}. Przepraszamy!"},
        format="json",
    )

    data = response.json()
    assert data["sent_text"] == "Mamy opoznienie, Zofia. Przepraszamy!"
    assert data["sms"] == {
        "characters": 37,
        "parts": 1,
        "unicode_characters": [],
        "cost": "0.16",
    }


def test_a_manual_sms_goes_at_once(owner, salon, zofia):
    booking = visit(salon)

    response = owner.post(
        SEND,
        {"booking": booking.pk, "channel": "sms", "text": "Opóźnienie 15 min, {imie}."},
        format="json",
    )

    assert response.status_code == 201, response.json()
    assert (response.json()["kind"], response.json()["status"]) == ("manual", "sent")
    assert [(sms.to, sms.text) for sms in providers.outbox] == [
        ("+48601234567", "Opoznienie 15 min, Zofia.")
    ]
    message = Message.objects.get()
    assert (message.booking, message.created_by) == (booking, owner.user)


def test_a_manual_email_from_the_client_card(owner, salon, zofia):
    consent(zofia, ConsentChannel.EMAIL)

    response = owner.post(
        SEND,
        {"client": zofia.pk, "channel": "email", "subject": "", "text": "Cześć {imie}"},
        format="json",
    )

    assert response.status_code == 201, response.json()
    assert [(m.to, m.subject, m.body.splitlines()[0]) for m in mail.outbox] == [
        (["zofia@example.com"], salon.tenant.name, "Cześć Zofia")
    ]


def test_a_provider_error_leaves_it_for_the_retries(owner, salon, zofia, monkeypatch):
    def fail(self, sms):
        raise SmsError("SMSAPI: timed out")

    monkeypatch.setattr(providers.FakeSmsProvider, "send", fail)

    body = {"client": zofia.pk, "channel": "sms", "text": "Hej"}

    response = owner.post(SEND, body, format="json")

    assert (response.status_code, response.json()["status"]) == (201, "scheduled")


def test_without_consent_only_manage_messaging_may_send_after_confirming(
    owner, api_client_for, tenant_a, salon
):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    body = {"client": salon.zofia.pk, "channel": "sms", "text": "Hej"}

    preview = owner.post(PREVIEW, body, format="json").json()
    refused = owner.post(SEND, body, format="json")
    forbidden = reception.post(SEND, {**body, "ignore_consent": True}, format="json")
    confirmed = owner.post(SEND, {**body, "ignore_consent": True}, format="json")

    assert (preview["problem"], preview["consent_missing"]) == (
        "Brak zgody na powiadomienia SMS.",
        True,
    )
    assert refused.json() == {"detail": "Brak zgody na powiadomienia SMS."}
    assert forbidden.status_code == 403
    assert (confirmed.status_code, confirmed.json()["status"]) == (201, "sent")
    assert Message.objects.get().consent_overridden is True


def test_no_phone_cannot_be_confirmed_away(owner, salon):
    response = owner.post(
        PREVIEW, {"client": salon.zofia.pk, "channel": "sms", "text": "Hej"}, format="json"
    )

    assert response.json()["consent_missing"] is False


def test_who_may_send(api_client_for, tenant_a, salon, zofia):
    others = visit(salon, person=salon.ola)
    staff = api_client_for(
        tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_CLIENTS, Perm.MANAGE_OWN_BOOKINGS]
    )
    no_clients = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_OWN_BOOKINGS])
    body = {"client": zofia.pk, "channel": "sms", "text": "Hej"}

    about_visit = staff.post(SEND, {"booking": others.pk, "channel": "sms", "text": "Hej"})
    about_client = staff.post(SEND, body)
    not_allowed = no_clients.post(SEND, body)

    # Whoever manages clients may write to a client from her card.
    assert (about_visit.status_code, about_client.status_code, not_allowed.status_code) == (
        403,
        201,
        403,
    )


def test_unknown_variables_and_an_empty_text_are_refused(owner, salon, zofia):
    unknown = owner.post(SEND, {"client": zofia.pk, "channel": "sms", "text": "Hej {imię}"})
    empty = owner.post(SEND, {"client": zofia.pk, "channel": "sms", "text": " "})

    assert list(unknown.json()) == ["text"]
    assert empty.json() == {"text": ["Wpisz treść wiadomości."]}


def test_a_client_card_lists_her_messages_and_consents(owner, salon, zofia):
    owner.post(SEND, {"client": zofia.pk, "channel": "sms", "text": "Pierwsza"})
    owner.post(SEND, {"client": zofia.pk, "channel": "sms", "text": "Druga"})

    response = owner.get(reverse("messaging-client", kwargs={"client_id": zofia.pk}))

    assert [m["text"] for m in response.json()["messages"]] == ["Druga", "Pierwsza"]
    assert response.json()["consents"] == {"sms": True, "email": False}
    assert Message.objects.filter(status=MessageStatus.SENT).count() == 2
