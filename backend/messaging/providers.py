"""Sending SMS through a provider interface (ADR 005) and e-mail through Django's backend.

``settings.SMS_PROVIDER`` picks the provider: ``smsapi`` in production once the account is
ready, ``console`` (prints, sends nothing) in development and until then, ``fake`` in tests.
"""

import sys
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

import httpx
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.urls import reverse

from .sms_text import count_sms


@dataclass(frozen=True)
class Sms:
    to: str  # E.164, e.g. +48601234567
    text: str
    # The registered sender name; empty uses the provider's test or default sender.
    sender: str = ""
    # Our key of the message, returned in delivery reports (letters and digits).
    idx: str = ""


@dataclass(frozen=True)
class SentSms:
    provider_id: str
    parts: int | None
    cost: Decimal | None


class SmsError(Exception):
    """The provider did not take the message. ``permanent`` errors will fail again on retry."""

    def __init__(self, message: str, *, code: int | None = None, permanent: bool = False):
        super().__init__(message)
        self.code = code
        self.permanent = permanent


class Writer(Protocol):
    def write(self, text: str, /) -> object: ...


class SmsProvider(Protocol):
    def send(self, sms: Sms) -> SentSms: ...


class SmsApiProvider:
    """SMSAPI.pl (https://www.smsapi.pl/docs, "Wysyłka SMS" and "Kody błędów")."""

    URL = "https://api.smsapi.pl/sms.do"
    TIMEOUT = 10.0
    # Errors about the message itself: invalid text or number, sender, blacklists.
    PERMANENT_ERRORS = frozenset({11, 12, 13, 14, 33, 57, 59})
    # ``check_idx``: a message with this idx was already sent in the last 24 h.
    DUPLICATE_IDX = 53

    def __init__(
        self, token: str, notify_url: str = "", transport: httpx.BaseTransport | None = None
    ):
        if not token:
            raise ImproperlyConfigured("SMSAPI_TOKEN is not set.")
        self.token = token
        self.notify_url = notify_url
        self.transport = transport

    def request_data(self, sms: Sms) -> dict[str, str]:
        data = {
            "to": sms.to.removeprefix("+"),
            "message": sms.text,
            "format": "json",
            # SMSAPI reads windows-1250 unless told otherwise.
            "encoding": "utf-8",
            # Replaces the Polish letters we may have left in (DECISIONS.md "SMS / e-mail").
            "normalize": "1",
        }
        if sms.sender:
            data["from"] = sms.sender
        if sms.idx:
            data["idx"] = sms.idx
            data["check_idx"] = "1"
        if self.notify_url:
            data["notify_url"] = self.notify_url
        return data

    def send(self, sms: Sms) -> SentSms:
        try:
            with httpx.Client(transport=self.transport, timeout=self.TIMEOUT) as http:
                response = http.post(
                    self.URL,
                    data=self.request_data(sms),
                    headers={"Authorization": f"Bearer {self.token}"},
                )
        except httpx.HTTPError as error:
            raise SmsError(f"SMSAPI: {error}") from error
        try:
            body: Any = response.json()
        except ValueError:
            raise SmsError(f"SMSAPI answered {response.status_code} without JSON.") from None
        if not isinstance(body, dict):
            raise SmsError(f"SMSAPI answered {response.status_code} with unexpected JSON.")
        code = body.get("error")
        if code:
            number = code if isinstance(code, int) else None
            raise SmsError(
                f"SMSAPI error {code}: {body.get('message', '')}".strip(),
                code=number,
                permanent=number in self.PERMANENT_ERRORS,
            )
        sent = (body.get("list") or [None])[0]
        if not isinstance(sent, dict) or not sent.get("id"):
            raise SmsError(f"SMSAPI answered {response.status_code} without a message id.")
        points = sent.get("points")
        return SentSms(
            provider_id=str(sent["id"]),
            parts=sent.get("parts"),
            cost=Decimal(str(points)) if points is not None else None,
        )


class ConsoleSmsProvider:
    """Prints the SMS instead of sending it: development, and the test mode before SMSAPI."""

    def __init__(self, stream: Writer | None = None):
        self.stream = stream or sys.stdout

    def send(self, sms: Sms) -> SentSms:
        count = count_sms(sms.text)
        self.stream.write(
            f"--- SMS to {sms.to} from {sms.sender or '(test sender)'}: "
            f"{count.characters} characters, {count.parts} part(s)\n{sms.text}\n---\n"
        )
        return SentSms(provider_id=f"console-{sms.idx[:24]}", parts=count.parts, cost=None)


# Messages FakeSmsProvider "sent", like django.core.mail.outbox; tests clear it.
outbox: list[Sms] = []


class FakeSmsProvider:
    """For tests: keeps the SMS in ``outbox``, or raises ``error`` when one is given."""

    def __init__(self, error: SmsError | None = None):
        self.error = error

    def send(self, sms: Sms) -> SentSms:
        if self.error is not None:
            raise self.error
        outbox.append(sms)
        return SentSms(
            provider_id=f"fake-{len(outbox)}", parts=count_sms(sms.text).parts, cost=None
        )


def delivery_report_url() -> str:
    """Where SMSAPI sends delivery reports; empty without a secret, so no reports are asked for.

    The SPA and the API share one origin, so the public address is ``FRONTEND_URL``.
    """
    secret = settings.SMSAPI_REPORT_SECRET
    if not secret:
        return ""
    path = reverse("messaging-delivery-report", kwargs={"secret": secret})
    return f"{settings.FRONTEND_URL}{path}"


def get_sms_provider() -> SmsProvider:
    name = settings.SMS_PROVIDER
    if name == "smsapi":
        return SmsApiProvider(settings.SMSAPI_TOKEN, notify_url=delivery_report_url())
    if name == "console":
        return ConsoleSmsProvider()
    if name == "fake":
        return FakeSmsProvider()
    raise ImproperlyConfigured(f"Unknown SMS_PROVIDER {name!r}.")


def send_email(to: str, subject: str, body: str) -> None:
    """Through ``MAILERS`` (Brevo SMTP in production, Mailpit or the console in development)."""
    send_mail(subject, body, None, [to])
