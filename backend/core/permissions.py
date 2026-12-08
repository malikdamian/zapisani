from rest_framework.permissions import BasePermission

from .models import Perm


def HasPerm(perm: Perm) -> type[BasePermission]:
    """``permission_classes = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE)]``"""

    class HasPermission(BasePermission):
        def has_permission(self, request, view) -> bool:
            membership = getattr(request, "membership", None)
            return membership is not None and membership.has_perm(perm)

    HasPermission.__name__ = HasPermission.__qualname__ = f"HasPerm({perm.value})"
    return HasPermission
