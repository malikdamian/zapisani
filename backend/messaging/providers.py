"""Sending SMS through a provider interface (ADR 005) and e-mail through Django's backend.

``settings.SMS_PROVIDER`` picks the provider: ``smsapi`` in production once the account is
ready, ``console`` (prints, sends nothing) in development and until then, ``fake`` in tests.
"""

import logging
import sys
from dataclasses import dataclass
from decimal import Decimal
from email.headerregistry import Address
from email.utils import parseaddr
from typing import Any, Protocol

import httpx
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext as _

from .models import MessagingSettings
from .sms_text import count_sms

logger = logging.getLogger(__name__)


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

    def flush(self) -> object: ...


@dataclass(frozen=True)
class SmsAccount:
    """What the provider says about the account; ``None`` where it cannot tell."""

    connected: bool
    # SMSAPI's points: PLN on a prepaid account.
    balance: Decimal | None = None
    # "active", "pending" (registered, not approved yet), "missing" or "" without a name.
    sender_status: str = ""
    error: str = ""


class SmsProvider(Protocol):
    def send(self, sms: Sms) -> SentSms: ...

    def account(self, sender: str) -> SmsAccount: ...


class SmsApiProvider:
    """SMSAPI.pl (https://www.smsapi.pl/docs, "Wysyłka SMS" and "Kody błędów")."""

    API = "https://api.smsapi.pl"
    URL = f"{API}/sms.do"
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

    def account(self, sender: str) -> SmsAccount:
        """The balance ("Profil" in the docs) and the sender name's status ("Pola nadawcy")."""
        try:
            with self.client() as http:
                profile = http.get(f"{self.API}/profile").json()
                status: Any = (
                    http.get(f"{self.API}/sms/sendernames/{sender}").json() if sender else {}
                )
        except (httpx.HTTPError, ValueError) as error:
            # The details stay in the log; the page only says the account did not answer.
            logger.warning("SMSAPI account check failed: %s", error)
            return SmsAccount(connected=False, error=_("SMSAPI did not answer."))
        if not isinstance(profile, dict) or "points" not in profile:
            message = profile.get("message", "") if isinstance(profile, dict) else ""
            return SmsAccount(connected=False, error=f"SMSAPI: {message}".strip())
        sender_status = ""
        if sender:
            state = status.get("status") if isinstance(status, dict) else None
            sender_status = {"ACTIVE": "active", "INACTIVE": "pending"}.get(str(state), "missing")
        return SmsAccount(
            connected=True,
            balance=Decimal(str(profile["points"])),
            sender_status=sender_status,
        )

    def client(self) -> httpx.Client:
        return httpx.Client(
            transport=self.transport,
            timeout=self.TIMEOUT,
            headers={"Authorization": f"Bearer {self.token}"},
        )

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
        # Printed at once, also when the output goes to a file.
        self.stream.flush()
        return SentSms(provider_id=f"console-{sms.idx[:24]}", parts=count.parts, cost=None)

    def account(self, sender: str) -> SmsAccount:
        return SmsAccount(connected=False)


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

    def account(self, sender: str) -> SmsAccount:
        return SmsAccount(connected=False)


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


def email_sender(salon: MessagingSettings) -> str:
    """ "Salon Demo <no-reply@zapisani.pl>": the salon's name on the server's address."""
    name = salon.email_sender_name or salon.tenant.name
    return str(Address(display_name=name, addr_spec=parseaddr(settings.DEFAULT_FROM_EMAIL)[1]))


def send_email(to: str, subject: str, body: str, salon: MessagingSettings) -> None:
    """Through ``MAILERS`` (Brevo SMTP in production, Mailpit or the console in development):
    the text as it is, and the same in a simple HTML layout with the salon's name."""
    html = render_to_string(
        "emails/salon_message.html",
        {"salon": salon.email_sender_name or salon.tenant.name, "text": body},
    )
    email = EmailMultiAlternatives(
        subject,
        body,
        email_sender(salon),
        [to],
        reply_to=[salon.email_reply_to] if salon.email_reply_to else None,
    )
    email.attach_alternative(html, "text/html")
    email.send()
