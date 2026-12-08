"""Finding the tenant of the current request (ADR 002)."""

from collections.abc import Callable
from typing import cast

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.http import HttpRequest, HttpResponse

from .models import Membership, Tenant, User


class TenantHttpRequest(HttpRequest):
    """The attributes TenantMiddleware sets, for type checking."""

    membership: Membership | None
    tenant: Tenant | None


def request_membership(request: object) -> Membership | None:
    """The membership TenantMiddleware set on a Django or DRF request."""
    membership: Membership | None = getattr(request, "membership", None)
    return membership


def request_tenant(request: object) -> Tenant | None:
    tenant: Tenant | None = getattr(request, "tenant", None)
    return tenant


def get_active_membership(user: AbstractBaseUser | AnonymousUser | None) -> Membership | None:
    """The membership the user works in: active, in an active business, oldest first."""
    if not isinstance(user, User) or not user.is_active:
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
        tenant_request = cast(TenantHttpRequest, request)
        tenant_request.membership = membership
        tenant_request.tenant = membership.tenant if membership else None
        return self.get_response(request)
