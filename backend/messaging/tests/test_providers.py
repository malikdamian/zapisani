import io
from decimal import Decimal
from urllib.parse import parse_qs

import httpx
import pytest
from django.core import mail
from django.core.exceptions import ImproperlyConfigured

from messaging import providers
from messaging.providers import (
    ConsoleSmsProvider,
    FakeSmsProvider,
    Sms,
    SmsApiProvider,
    SmsError,
    delivery_report_url,
    get_sms_provider,
    send_email,
)

SMS = Sms(to="+48601234567", text="Dzien dobry Natalia!", sender="SalonDemo", idx="abc123")


def smsapi(answer, status=200, requests=None):
    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(
            status,
            content=answer if isinstance(answer, bytes) else None,
            json=None if isinstance(answer, bytes) else answer,
        )

    return SmsApiProvider("token-1", "https://app.test/report", httpx.MockTransport(handle))


SENT = {
    "count": 1,
    "list": [
        {
            "id": "1460969715572091219",
            "points": 0.16,
            "number": "48601234567",
            "status": "QUEUE",
            "error": None,
            "idx": "abc123",
            "parts": 1,
        }
    ],
}


def test_smsapi_gets_the_message_with_our_options():
    requests: list[httpx.Request] = []

    sent = smsapi(SENT, requests=requests).send(SMS)

    assert sent == providers.SentSms("1460969715572091219", 1, Decimal("0.16"))
    request = requests[0]
    assert str(request.url) == "https://api.smsapi.pl/sms.do"
    assert request.headers["Authorization"] == "Bearer token-1"
    assert {key: value[0] for key, value in parse_qs(request.content.decode()).items()} == {
        "to": "48601234567",
        "message": "Dzien dobry Natalia!",
        "from": "SalonDemo",
        "format": "json",
        "encoding": "utf-8",
        "normalize": "1",
        "idx": "abc123",
        "check_idx": "1",
        "notify_url": "https://app.test/report",
    }


def test_without_a_sender_smsapi_uses_the_accounts_default():
    requests: list[httpx.Request] = []

    smsapi(SENT, requests=requests).send(Sms(to="+48601234567", text="x"))

    sent = parse_qs(requests[0].content.decode())
    assert "from" not in sent
    assert "idx" not in sent


@pytest.mark.parametrize(
    ("code", "permanent"), [(13, True), (14, True), (103, False), (201, False)]
)
def test_smsapi_errors_say_whether_a_retry_can_help(code, permanent):
    with pytest.raises(SmsError) as error:
        smsapi({"error": code, "message": "Nope"}).send(SMS)

    assert (error.value.code, error.value.permanent) == (code, permanent)
    assert str(error.value) == f"SMSAPI error {code}: Nope"


@pytest.mark.parametrize(
    "answer",
    [httpx.ConnectTimeout("timed out"), b"<html>Bad gateway</html>", {"count": 0, "list": []}, []],
)
def test_network_and_odd_answers_are_temporary_errors(answer):
    with pytest.raises(SmsError) as error:
        smsapi(answer, status=502 if isinstance(answer, bytes) else 200).send(SMS)

    assert error.value.permanent is False


def test_smsapi_needs_a_token():
    with pytest.raises(ImproperlyConfigured):
        SmsApiProvider("")


def test_the_console_provider_prints_the_message_with_its_parts():
    stream = io.StringIO()

    sent = ConsoleSmsProvider(stream).send(SMS)

    assert stream.getvalue() == (
        "--- SMS to +48601234567 from SalonDemo: 20 characters, 1 part(s)\n"
        "Dzien dobry Natalia!\n---\n"
    )
    assert (sent.provider_id, sent.parts, sent.cost) == ("console-abc123", 1, None)


def test_the_fake_provider_keeps_messages_or_fails():
    FakeSmsProvider().send(SMS)

    assert providers.outbox == [SMS]
    with pytest.raises(SmsError):
        FakeSmsProvider(SmsError("down")).send(SMS)


def test_the_setting_picks_the_provider(settings):
    settings.SMS_PROVIDER = "console"
    assert isinstance(get_sms_provider(), ConsoleSmsProvider)

    settings.SMS_PROVIDER = "smsapi"
    settings.SMSAPI_TOKEN = "token-1"
    assert isinstance(get_sms_provider(), SmsApiProvider)

    settings.SMS_PROVIDER = "carrier-pigeon"
    with pytest.raises(ImproperlyConfigured):
        get_sms_provider()


def test_reports_are_asked_for_only_with_a_secret(settings):
    assert delivery_report_url() == ""

    settings.SMSAPI_REPORT_SECRET = "s3cret"
    assert delivery_report_url() == "http://app.test/api/messaging/sms/callback/s3cret/"


def test_emails_go_through_djangos_backend():
    send_email("natalia@example.com", "Przypomnienie", "Dzień dobry!")

    assert [(m.to, m.subject, m.body) for m in mail.outbox] == [
        (["natalia@example.com"], "Przypomnienie", "Dzień dobry!")
    ]
