from decimal import Decimal

import httpx
import pytest
from django.core import mail
from django.urls import reverse

from core.models import Role
from messaging import providers
from messaging.providers import SmsAccount, SmsApiProvider, SmsError

STATUS_URL = reverse("messaging-status")
TEST_URL = reverse("messaging-test")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.mark.parametrize(("role", "status"), [(Role.MANAGER, 200), (Role.RECEPTION, 403)])
def test_status_and_test_need_manage_messaging(api_client_for, tenant_a, role, status):
    client = api_client_for(tenant_a, role=role)

    assert client.get(STATUS_URL).status_code == status
    test = client.post(TEST_URL, {"channel": "email"}, format="json")
    assert test.status_code == status


def test_status_in_test_mode(owner):
    assert owner.get(STATUS_URL).json() == {
        "sms": {
            "mode": "test",
            "connected": False,
            "balance": None,
            "sender": "",
            "sender_status": "",
            "error": "",
        },
        "email": {"mode": "test", "sender": "Zapisani <no-reply@localhost>"},
    }


def test_status_with_smsapi(owner, settings, monkeypatch):
    settings.SMS_PROVIDER = "smsapi"
    settings.SMSAPI_TOKEN = "token-1"
    owner.patch(reverse("messaging-settings"), {"sms_sender": "SalonDemo"}, format="json")
    monkeypatch.setattr(
        SmsApiProvider,
        "account",
        lambda self, sender: SmsAccount(True, Decimal("198.4"), "pending" if sender else ""),
    )

    sms = owner.get(STATUS_URL).json()["sms"]

    assert sms == {
        "mode": "smsapi",
        "connected": True,
        "balance": "198.40",
        "sender": "SalonDemo",
        "sender_status": "pending",
        "error": "",
    }


def test_a_test_sms_goes_to_the_given_number_with_the_sample_visit(owner):
    response = owner.post(
        TEST_URL,
        {
            "channel": "sms",
            "text": "Dzień dobry {imie}! {data} o {godzina}",
            "phone": "601 234 567",
        },
        format="json",
    )

    assert response.json() == {
        "to": "+48601234567",
        "text": "Dzien dobry Natalia! wt 22.12 o 10:30",
    }
    assert [(sms.to, sms.text) for sms in providers.outbox] == [
        ("+48601234567", "Dzien dobry Natalia! wt 22.12 o 10:30")
    ]


def test_a_test_sms_without_a_template_has_a_default_text(owner):
    owner.post(TEST_URL, {"channel": "sms", "phone": "+48601234567"}, format="json")

    assert providers.outbox[0].text == "Wiadomosc probna z Zapisani. Salon A"


@pytest.mark.parametrize("phone", ["", "123", "+48123123123"])
def test_a_test_sms_needs_a_phone(owner, phone):
    response = owner.post(TEST_URL, {"channel": "sms", "phone": phone}, format="json")

    assert (response.status_code, list(response.json())) == (400, ["phone"])
    assert providers.outbox == []


def test_a_provider_error_is_shown(owner, monkeypatch):
    def fail(self, sms):
        raise SmsError("SMSAPI error 14: Invalid sender")

    monkeypatch.setattr(providers.FakeSmsProvider, "send", fail)

    response = owner.post(TEST_URL, {"channel": "sms", "phone": "601234567"}, format="json")

    assert response.status_code == 400
    assert response.json()["detail"] == "SMSAPI error 14: Invalid sender"


def test_a_test_email_goes_to_the_persons_own_address(owner):
    response = owner.post(
        TEST_URL,
        {"channel": "email", "subject": "Wizyta {data}", "text": "Cześć {imie}"},
        format="json",
    )

    assert response.json()["to"] == owner.user.email
    assert [(m.to, m.subject, m.body) for m in mail.outbox] == [
        ([owner.user.email], "Wizyta wt 22.12", "Cześć Natalia\n\n—\nSalon A")
    ]


def test_a_test_rejects_unknown_variables(owner):
    response = owner.post(TEST_URL, {"channel": "email", "text": "{nope}"}, format="json")

    assert response.status_code == 400


def smsapi(routes):
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token-1"
        return httpx.Response(200, json=routes[request.url.path])

    return SmsApiProvider("token-1", transport=httpx.MockTransport(handle))


@pytest.mark.parametrize(
    ("state", "expected"), [("ACTIVE", "active"), ("INACTIVE", "pending"), (None, "missing")]
)
def test_smsapi_account_reads_the_balance_and_the_sender(state, expected):
    sender = (
        {"sender": "SalonDemo", "is_default": False, "status": state}
        if state
        else {"message": "Sendername not exists", "error": "not_found_sendername"}
    )
    provider = smsapi(
        {"/profile": {"name": "Salon", "points": 198.4}, "/sms/sendernames/SalonDemo": sender}
    )

    account = provider.account("SalonDemo")

    assert account == SmsAccount(True, Decimal("198.4"), expected)


def test_smsapi_account_with_a_wrong_token():
    provider = smsapi(
        {"/profile": {"message": "Authorization failed", "error": "authorization_failed"}}
    )

    assert provider.account("") == SmsAccount(False, error="SMSAPI: Authorization failed")
