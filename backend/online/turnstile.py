"""Cloudflare Turnstile: tells people from robots before an SMS is paid for (ADR 017).

https://developers.cloudflare.com/turnstile/get-started/server-side-validation/
"""

import logging

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)

URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TIMEOUT = 5.0


def is_person(token: str, ip: str, transport: httpx.BaseTransport | None = None) -> bool:
    """``False`` also when Cloudflare does not answer: every code costs the salon money."""
    secret = settings.TURNSTILE_SECRET_KEY
    if not secret or not token:
        return False
    data = {"secret": secret, "response": token, "remoteip": ip}
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT) as http:
            answer = http.post(URL, data=data).json()
    except (httpx.HTTPError, ValueError) as error:
        logger.warning("Turnstile did not answer: %s", error)
        return False
    return isinstance(answer, dict) and answer.get("success") is True
