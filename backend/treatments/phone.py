"""The client's own phone (TRT-6, ADR 014): the code opens the form once, and from then on a cookie
that works only for this form takes the place of a login."""

import secrets
from typing import Final
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import HttpRequest, HttpResponseBase
from django.utils import timezone

from .models import SigningSession
from .signing import SIGNING_TIME, hash_token

COOKIE: Final = "signing"
COOKIE_PATH: Final = "/api/signing/"
WRONG_CODES_LIMIT = 20
WRONG_CODES_SECONDS = 15 * 60


class WrongCode(Exception):
    pass


class CodeUsed(Exception):
    def __init__(self, signing: SigningSession) -> None:
        self.signing = signing


def code_url(token: str) -> str:
    # After "#", so the token reaches neither the server's logs nor other pages.
    return f"{settings.FRONTEND_URL}/karta#{token}"


def codes_work() -> bool:
    """A phone cannot open an address that means the computer itself."""
    return urlsplit(settings.FRONTEND_URL).hostname not in ("localhost", "127.0.0.1", "::1")


@transaction.atomic
def open_code(token: str) -> tuple[SigningSession, str]:
    """Returns the session and the value of the cookie. A form that already ended is returned with
    an empty value, so the page can say what happened."""
    codes = SigningSession.objects.select_for_update().exclude(token_hash="")
    signing = codes.filter(token_hash=hash_token(token)).first()
    if signing is None:
        raise WrongCode
    if not signing.is_open:
        return signing, ""
    if signing.opened_at is not None:
        raise CodeUsed(signing)
    value = secrets.token_urlsafe(32)
    signing.opened_at = timezone.now()
    signing.cookie_hash = hash_token(value)
    signing.save()
    return signing, value


def set_cookie(response: HttpResponseBase, value: str) -> None:
    response.set_cookie(
        COOKIE,
        value,
        # Longer than the form itself, so the page can still say that the time ended.
        max_age=2 * SIGNING_TIME,
        path=COOKIE_PATH,
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite="Strict",
    )


def opened_on(request: HttpRequest) -> SigningSession | None:
    """The form this browser opened with a code."""
    value = request.COOKIES.get(COOKIE)
    if not value:
        return None
    return SigningSession.objects.filter(cookie_hash=hash_token(value)).first()


def _wrong_codes_key(ip: str) -> str:
    # Not the counter of logins: the client is often in the same network as the salon.
    return f"wrong-codes:{ip}"


def too_many_wrong_codes(ip: str) -> bool:
    return int(cache.get(_wrong_codes_key(ip), 0)) >= WRONG_CODES_LIMIT


def count_wrong_code(ip: str) -> None:
    key = _wrong_codes_key(ip)
    cache.add(key, 0, timeout=WRONG_CODES_SECONDS)
    try:
        cache.incr(key)
    except ValueError:  # The key expired between add() and incr().
        cache.set(key, 1, timeout=WRONG_CODES_SECONDS)
