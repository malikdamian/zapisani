from types import SimpleNamespace
from typing import Any, cast

import pytest

from core.models import Membership, Perm, Role
from core.permissions import HasPerm

EVERYTHING = set(Perm)
DEFAULTS = {
    Role.OWNER: EVERYTHING,
    Role.MANAGER: EVERYTHING,
    # No finance access and only their own earnings (W03).
    Role.RECEPTION: {Perm.EDIT_OWN_SCHEDULE},
    Role.STAFF: {Perm.EDIT_OWN_SCHEDULE},
}


@pytest.mark.parametrize("perm", Perm)
@pytest.mark.parametrize("role", Role)
def test_default_permissions_of_each_role(role, perm):
    assert Membership(role=role).has_perm(perm) == (perm in DEFAULTS[role])


def test_overrides_change_single_permissions():
    membership = Membership(
        role=Role.STAFF, permission_overrides={"view_finance": True, "edit_own_schedule": False}
    )

    assert membership.permissions == [Perm.VIEW_FINANCE]


def test_owner_always_has_every_permission():
    owner = Membership(role=Role.OWNER, permission_overrides={"view_finance": False})

    assert set(owner.permissions) == EVERYTHING


def test_overrides_of_removed_flags_are_ignored():
    membership = Membership(role=Role.STAFF, permission_overrides={"old_flag": True})

    assert membership.permissions == [Perm.EDIT_OWN_SCHEDULE]


def test_set_permissions_stores_only_changes_from_the_role_defaults():
    membership = Membership(role=Role.MANAGER)

    membership.set_permissions(EVERYTHING - {Perm.EXPORT_DATA})

    assert membership.permission_overrides == {"export_data": False}


def test_has_perm_checks_the_membership_of_the_request():
    permission = HasPerm(Perm.VIEW_FINANCE)()

    def allowed(**request) -> bool:
        fake_request = cast(Any, SimpleNamespace(**request))
        return permission.has_permission(fake_request, view=cast(Any, None))

    assert allowed(membership=Membership(role=Role.MANAGER))
    assert not allowed(membership=Membership(role=Role.STAFF))
    assert not allowed(membership=None)
    assert not allowed()
