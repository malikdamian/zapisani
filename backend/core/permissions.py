from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from .models import Membership, Perm
from .tenancy import request_membership


def HasPerm(perm: Perm) -> type[BasePermission]:
    """``permission_classes = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE)]``"""

    class HasPermission(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            membership = request_membership(request)
            return membership is not None and membership.has_perm(perm)

    HasPermission.__name__ = HasPermission.__qualname__ = f"HasPerm({perm.value})"
    return HasPermission


def current_membership(request: Request) -> Membership:
    """The membership of the request, for views that cannot work without one."""
    membership = request_membership(request)
    if membership is None:
        raise PermissionDenied(_("Your account is not active in any business."))
    return membership
