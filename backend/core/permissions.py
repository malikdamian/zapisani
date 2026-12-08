from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from .models import Membership, Perm
from .tenancy import request_membership


def HasPerm(perm: Perm, *, write: Perm | None = None) -> type[BasePermission]:
    """``permission_classes = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE)]``

    With ``write``, changes (POST, PATCH, ...) need that permission as well, e.g.
    ``HasPerm(Perm.VIEW_FINANCE, write=Perm.MANAGE_FINANCE)``.
    """

    class HasPermission(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            membership = request_membership(request)
            if membership is None or not membership.has_perm(perm):
                return False
            return write is None or request.method in SAFE_METHODS or membership.has_perm(write)

    name = f"HasPerm({perm.value}, write={write.value})" if write else f"HasPerm({perm.value})"
    HasPermission.__name__ = HasPermission.__qualname__ = name
    return HasPermission


def current_membership(request: Request) -> Membership:
    """The membership of the request, for views that cannot work without one."""
    membership = request_membership(request)
    if membership is None:
        raise PermissionDenied(_("Your account is not active in any business."))
    return membership
