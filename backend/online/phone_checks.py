"""Proving a phone number with an SMS code, and remembering the browser (ADR 017).

Nothing here looks a client up by her number, so neither an answer nor its time can show whether
the salon knows her.
"""

import datetime as dt
import hashlib
import logging
import secrets
import uuid
from enum import StrEnum
from typing import Final
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest
from django.http.response import HttpResponseBase
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from core.models import Tenant
from messaging.models import Channel, Message, MessageKind, MessageStatus
from messaging.providers import Sms, SmsError, get_sms_provider
from messaging.sms_text import sms_text
from messaging.templates import messaging_settings

from .models import OnlineBookingSettings, PhoneCheck, RememberedPhone

logger = logging.getLogger(__name__)

CODE_VALID = dt.timedelta(minutes=10)
MAX_TRIES = 5
CODES_PER_PHONE = 3
CODES_PER_PHONE_IN = dt.timedelta(hours=1)
# Long enough to explain a complaint about codes.
KEPT = dt.timedelta(days=30)

COOKIE: Final = "booking_phone"
REMEMBERED_FOR = dt.timedelta(days=183)
PROVED_FOR = dt.timedelta(minutes=30)

# The last line lets phones fill the code in by themselves, and only on our page.
SMS_TEXT = "Kod do rezerwacji online: {code}. Wazny 10 minut. {salon}\n@{host} #{code}"
MAX_SALON_NAME = 40
HIDDEN_CODE = "******"


class CodeProblem(StrEnum):
    PHONE_LIMIT = "phone_limit"
    DAILY_LIMIT = "daily_limit"
    NOT_SENT = "not_sent"
    WRONG_CODE = "wrong_code"
    CODE_ENDED = "code_ended"


class CodeRefused(Exception):
    def __init__(self, problem: CodeProblem) -> None:
        super().__init__(problem.value)
        self.problem = problem


def _code_hash(check_id: uuid.UUID, code: str) -> str:
    # With the server's secret: a plain hash of six digits is guessed in a second.
    return salted_hmac("online.PhoneCheck", f"{check_id}:{code}", algorithm="sha256").hexdigest()


def _token_hash(token: str) -> str:
    # The token has 256 random bits, so it needs no slow hash.
    return hashlib.sha256(token.encode()).hexdigest()


def code_text(salon: Tenant, code: str) -> str:
    host = urlsplit(settings.BOOKING_PAGE_URL).netloc
    text = SMS_TEXT.format(code=code, salon=salon.name[:MAX_SALON_NAME].strip(), host=host)
    # Always without Polish letters, so the code is one SMS part.
    return sms_text(text, strip_diacritics=True)


def codes_today(tenant: Tenant) -> int:
    zone = ZoneInfo(tenant.time_zone)
    midnight = dt.datetime.combine(timezone.localdate(timezone=zone), dt.time(), zone)
    return PhoneCheck.objects.filter(tenant=tenant, created_at__gte=midnight).count()


def daily_limit_reached(tenant: Tenant) -> bool:
    """For the warning in SMS i e-mail: the page asks clients to call until midnight."""
    online = OnlineBookingSettings.objects.filter(tenant=tenant, is_enabled=True).first()
    return online is not None and codes_today(tenant) >= online.daily_sms_codes


def _new_check(online: OnlineBookingSettings, phone: str, code: str) -> PhoneCheck:
    now = timezone.now()
    with transaction.atomic():
        # Two requests at once must not both take the last code of the day.
        online = OnlineBookingSettings.objects.select_for_update().get(pk=online.pk)
        # In every salon together: the limit also protects the owner of the number.
        recent = PhoneCheck.objects.filter(phone=phone, created_at__gt=now - CODES_PER_PHONE_IN)
        if recent.count() >= CODES_PER_PHONE:
            raise CodeRefused(CodeProblem.PHONE_LIMIT)
        if codes_today(online.tenant) >= online.daily_sms_codes:
            raise CodeRefused(CodeProblem.DAILY_LIMIT)
        check_id = uuid.uuid4()
        return PhoneCheck.objects.create(
            id=check_id,
            tenant=online.tenant,
            phone=phone,
            code_hash=_code_hash(check_id, code),
            expires_at=now + CODE_VALID,
        )


def send_code(online: OnlineBookingSettings, phone: str) -> PhoneCheck:
    """Sends the SMS now, not through the outbox: the client is waiting for it."""
    salon = online.tenant
    code = f"{secrets.randbelow(10**6):06}"
    check = _new_check(online, phone, code)
    text = code_text(salon, code)
    message = Message(
        tenant=salon,
        kind=MessageKind.PHONE_CODE,
        channel=Channel.SMS,
        status=MessageStatus.SENT,
        recipient=phone,
        # Whoever reads the log must not be able to use the code.
        text=text.replace(code, HIDDEN_CODE),
    )
    sms = Sms(to=phone, text=text, sender=messaging_settings(salon).sms_sender, idx=message.idx)
    try:
        sent = get_sms_provider().send(sms)
    except SmsError as error:
        logger.warning("A booking code was not sent: %s", error)
        message.status, message.error = MessageStatus.FAILED, str(error)[:500]
        message.save()
        # A code that never left does not use up the limits.
        check.delete()
        raise CodeRefused(CodeProblem.NOT_SENT) from None
    message.provider_id, message.parts, message.cost = sent.provider_id, sent.parts, sent.cost
    message.sent_at = timezone.now()
    message.save()
    return check


def confirm_code(salon: Tenant, check_id: uuid.UUID, code: str) -> PhoneCheck:
    """The check with a right code. Each code works once."""
    now = timezone.now()
    with transaction.atomic():
        check = (
            PhoneCheck.objects.select_for_update()
            .filter(pk=check_id, tenant=salon, confirmed_at__isnull=True, expires_at__gt=now)
            .first()
        )
        if check is None or check.tries >= MAX_TRIES:
            raise CodeRefused(CodeProblem.CODE_ENDED)
        right = constant_time_compare(check.code_hash, _code_hash(check.pk, code))
        if right:
            check.confirmed_at = now
        else:
            check.tries += 1
        check.save()
    # Outside, so the used try is saved.
    if not right:
        ended = check.tries >= MAX_TRIES
        raise CodeRefused(CodeProblem.CODE_ENDED if ended else CodeProblem.WRONG_CODE)
    return check


def remember(
    request: HttpRequest, response: HttpResponseBase, check: PhoneCheck, *, for_long: bool
) -> RememberedPhone:
    """Gives the browser the proof: for this visit to the page, or for six months."""
    forget(request, response, check.tenant)
    token = secrets.token_urlsafe(32)
    now = timezone.now()
    phone = RememberedPhone.objects.create(
        tenant=check.tenant,
        token_hash=_token_hash(token),
        phone=check.phone,
        is_remembered=for_long,
        last_used_at=now,
        expires_at=now + (REMEMBERED_FOR if for_long else PROVED_FOR),
    )
    _set_cookie(response, phone, token)
    return phone


def _cookie_path(salon: Tenant) -> str:
    return f"/api/public/{salon.slug}/"


def _set_cookie(response: HttpResponseBase, phone: RememberedPhone, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=REMEMBERED_FOR if phone.is_remembered else None,
        path=_cookie_path(phone.tenant),
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite="Lax",
    )


def proved_phone(request: HttpRequest, salon: Tenant) -> RememberedPhone | None:
    """The phone this browser proved, if it still counts."""
    token = request.COOKIES.get(COOKIE)
    if not token:
        return None
    phone = (
        RememberedPhone.objects.select_related("tenant", "client")
        .filter(tenant=salon, token_hash=_token_hash(token), expires_at__gt=timezone.now())
        .first()
    )
    if phone is not None and phone.client is not None and phone.client.phone != phone.phone:
        # The salon changed her number: the old one may belong to somebody else by now.
        phone.delete()
        return None
    return phone


def extend(request: HttpRequest, response: HttpResponseBase, phone: RememberedPhone) -> None:
    """Six months count from the last visit to the page."""
    if not phone.is_remembered:
        return
    phone.last_used_at = timezone.now()
    phone.expires_at = phone.last_used_at + REMEMBERED_FOR
    phone.save()
    _set_cookie(response, phone, request.COOKIES[COOKIE])


def forget(request: HttpRequest, response: HttpResponseBase, salon: Tenant) -> None:
    """Ends the proof on the server, not only in the browser."""
    token = request.COOKIES.get(COOKIE)
    if token:
        RememberedPhone.objects.filter(tenant=salon, token_hash=_token_hash(token)).delete()
        response.delete_cookie(COOKIE, path=_cookie_path(salon), samesite="Lax")
