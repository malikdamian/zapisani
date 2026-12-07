"""Finding the tenant of the current request (ADR 002)."""

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from .models import Membership


def get_active_membership(user) -> Membership | None:
    """The membership the user works in: active, in an active business, oldest first."""
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    return (
        Membership.objects.filter(user=user, is_active=True, tenant__is_active=True)
        .select_related("tenant")
        .order_by("created_at", "pk")
        .first()
    )


def resolve_membership(request: HttpRequest) -> Membership | None:
    return get_active_membership(getattr(request, "user", None))


class TenantMiddleware:
    """Sets ``request.membership`` and ``request.tenant``. Must come after AuthenticationMiddleware.

    Both are None for anonymous users and for users without an active membership, so a
    deactivated person loses access on the next request.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        membership = resolve_membership(request)
        request.membership = membership
        request.tenant = membership.tenant if membership else None
        return self.get_response(request)
