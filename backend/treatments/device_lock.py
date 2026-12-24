"""Locks a login while the client has the device (ADR 014).

"Na tym urządzeniu" writes the signing session into the login's session. From then on the server
answers only the form and the unlock, so a reload, "back" or a typed address opens nothing else.
"""

from collections.abc import Callable
from typing import Final

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.translation import gettext as _

from .models import SigningSession

SESSION_KEY: Final = "signing_session"
ALLOWED_PREFIXES = ("/api/signing/", "/api/auth/csrf/")
HTTP_423_LOCKED = 423


def lock(request: HttpRequest, signing: SigningSession) -> None:
    request.session[SESSION_KEY] = signing.pk


def unlock(request: HttpRequest) -> None:
    request.session.pop(SESSION_KEY, None)


def locked_to(request: HttpRequest) -> SigningSession | None:
    """The form this login is locked to, also after it was signed, cancelled or expired."""
    signing_id = request.session.get(SESSION_KEY)
    if signing_id is None:
        return None
    return SigningSession.objects.filter(pk=signing_id).first()


class SigningLockMiddleware:
    """Must come after AuthenticationMiddleware."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if (
            SESSION_KEY in request.session
            # A login that ended (e.g. a changed password) opens nothing, and its owner must be
            # able to log in again.
            and request.user.is_authenticated
            and not request.path_info.startswith(ALLOWED_PREFIXES)
        ):
            return JsonResponse(
                {"detail": _("This device is locked to the client's form."), "code": "locked"},
                status=HTTP_423_LOCKED,
            )
        return self.get_response(request)
