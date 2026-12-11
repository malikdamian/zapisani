from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from .models import Membership, Perm
from .tenancy import request_membership


def HasPerm(*perms: Perm, write: Perm | None = None) -> type[BasePermission]:
    """``permission_classes = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE)]``

    Several flags are all needed. With ``write``, changes (POST, PATCH, ...) need that permission
    as well, e.g. ``HasPerm(Perm.VIEW_FINANCE, write=Perm.MANAGE_FINANCE)``.
    ``HasPerm(write=Perm.MANAGE_SERVICES)`` lets every member of the business read.
    """
    if not perms and write is None:
        raise ValueError("HasPerm needs at least one permission.")

    class HasPermission(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            membership = request_membership(request)
            if membership is None or not all(membership.has_perm(perm) for perm in perms):
                return False
            return write is None or request.method in SAFE_METHODS or membership.has_perm(write)

    flags = [perm.value for perm in perms] + ([f"write={write.value}"] if write else [])
    name = f"HasPerm({', '.join(flags)})"
    HasPermission.__name__ = HasPermission.__qualname__ = name
    return HasPermission


def current_membership(request: Request) -> Membership:
    """The membership of the request, for views that cannot work without one."""
    membership = request_membership(request)
    if membership is None:
        raise PermissionDenied(_("Your account is not active in any business."))
    return membership
