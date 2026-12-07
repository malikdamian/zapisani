"""Finding the tenant of the current request (ADR 002)."""

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from .models import Tenant


def resolve_tenant(request: HttpRequest) -> Tenant | None:
    """Return the tenant the request works on, or None.

    FND-4 (#5) reads it from the logged-in user's Membership. Until then no request has a tenant,
    so every tenant-scoped endpoint answers 403. Tests replace this function.
    """
    return None


class TenantMiddleware:
    """Sets ``request.tenant``. Must come after AuthenticationMiddleware."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.tenant = resolve_tenant(request)
        return self.get_response(request)
