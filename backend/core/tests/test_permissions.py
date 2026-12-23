from importlib import import_module
from types import SimpleNamespace
from typing import Any, cast

import pytest
from django.apps import apps

from core.models import Membership, Perm, Role
from core.permissions import HasPerm

EVERYTHING = set(Perm)
DEFAULTS = {
    Role.OWNER: EVERYTHING,
    # Deleting a visit made by mistake and removing a client's data are for the owner.
    Role.MANAGER: EVERYTHING - {Perm.DELETE_BOOKINGS, Perm.REMOVE_CLIENT_DATA},
    # No finance access and only their own earnings (W03); the front desk runs the cash desk.
    Role.RECEPTION: {
        Perm.EDIT_OWN_SCHEDULE,
        Perm.VIEW_OWN_EARNINGS,
        Perm.VIEW_ALL_SCHEDULES,
        Perm.CASH_DESK,
        Perm.CLOSE_VISITS,
        Perm.VIEW_ALL_BOOKINGS,
        Perm.MANAGE_CLIENTS,
        Perm.MANAGE_OWN_BOOKINGS,
        Perm.MANAGE_ALL_BOOKINGS,
    },
    # Staff see only their calendar; more is switched on for one person (UXR-8).
    Role.STAFF: set(),
}


@pytest.mark.parametrize("perm", Perm)
@pytest.mark.parametrize("role", Role)
def test_default_permissions_of_each_role(role, perm):
    assert Membership(role=role).has_perm(perm) == (perm in DEFAULTS[role])


@pytest.mark.parametrize(
    ("role", "allowed"),
    [(Role.OWNER, True), (Role.MANAGER, True), (Role.RECEPTION, False), (Role.STAFF, False)],
)
def test_only_owner_and_manager_manage_messaging_by_default(role, allowed):
    # DECISIONS.md "SMS / e-mail": the module needs `manage_messaging`.
    assert Membership(role=role).has_perm(Perm.MANAGE_MESSAGING) is allowed


def test_overrides_change_single_permissions():
    membership = Membership(
        role=Role.RECEPTION, permission_overrides={"view_finance": True, "cash_desk": False}
    )

    assert set(membership.permissions) == (DEFAULTS[Role.RECEPTION] | {Perm.VIEW_FINANCE}) - {
        Perm.CASH_DESK
    }


def test_owner_always_has_every_permission():
    owner = Membership(role=Role.OWNER, permission_overrides={"view_finance": False})

    assert set(owner.permissions) == EVERYTHING


def test_overrides_of_removed_flags_are_ignored():
    membership = Membership(role=Role.RECEPTION, permission_overrides={"old_flag": True})

    assert set(membership.permissions) == DEFAULTS[Role.RECEPTION]


def test_set_permissions_stores_only_changes_from_the_role_defaults():
    membership = Membership(role=Role.MANAGER)

    membership.set_permissions(DEFAULTS[Role.MANAGER] - {Perm.EXPORT_DATA})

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


@pytest.mark.parametrize(
    "method, permissions, allowed",
    [
        ("GET", [Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS], True),
        ("GET", [Perm.VIEW_FINANCE], False),
        ("GET", [Perm.VIEW_ALL_EARNINGS, Perm.MANAGE_FINANCE], False),
        ("PATCH", [Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS], False),
        ("PATCH", [Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS, Perm.MANAGE_FINANCE], True),
    ],
)
def test_has_perm_with_several_flags_needs_all_of_them(method, permissions, allowed):
    membership = Membership(role=Role.STAFF)
    membership.set_permissions(permissions)
    fake_request = cast(Any, SimpleNamespace(method=method, membership=membership))
    permission_class = HasPerm(Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS, write=Perm.MANAGE_FINANCE)

    assert permission_class().has_permission(fake_request, view=cast(Any, None)) is allowed
    assert permission_class.__name__ == (
        "HasPerm(view_finance, view_all_earnings, write=manage_finance)"
    )


@pytest.mark.parametrize(
    "method, permissions, allowed",
    [
        ("GET", [Perm.VIEW_FINANCE], True),
        ("POST", [Perm.VIEW_FINANCE], False),
        ("POST", [Perm.VIEW_FINANCE, Perm.MANAGE_FINANCE], True),
        ("PATCH", [Perm.MANAGE_FINANCE], False),
    ],
)
def test_has_perm_with_write_needs_both_permissions_for_changes(method, permissions, allowed):
    membership = Membership(role=Role.STAFF)
    membership.set_permissions(permissions)
    fake_request = cast(Any, SimpleNamespace(method=method, membership=membership))
    permission = HasPerm(Perm.VIEW_FINANCE, write=Perm.MANAGE_FINANCE)()

    assert permission.has_permission(fake_request, view=cast(Any, None)) is allowed


@pytest.mark.parametrize(
    "method, permissions, membership, allowed",
    [
        ("GET", [Perm.CASH_DESK], True, True),
        ("GET", [], True, False),
        ("GET", [], False, False),
        ("POST", [], True, False),
        ("PATCH", [Perm.MANAGE_SERVICES], True, True),
    ],
)
def test_has_perm_with_only_write_lets_whoever_has_a_flag_read(
    method, permissions, membership, allowed
):
    member = Membership(role=Role.STAFF)
    member.set_permissions(permissions)
    fake_request = cast(
        Any, SimpleNamespace(method=method, membership=member if membership else None)
    )
    permission_class = HasPerm(write=Perm.MANAGE_SERVICES)

    assert permission_class().has_permission(fake_request, view=cast(Any, None)) is allowed
    assert permission_class.__name__ == "HasPerm(write=manage_services)"


def test_has_perm_needs_a_flag():
    with pytest.raises(ValueError):
        HasPerm()


@pytest.mark.parametrize(
    ("role", "before", "after"),
    [
        # What was taken from one person is now taken from every staff member.
        ("staff", {"manage_clients": False, "view_finance": True}, {"view_finance": True}),
        ("staff", {"cash_desk": False}, {}),
        # Without the cash desk a person could not check out visits either.
        ("reception", {"cash_desk": False}, {"cash_desk": False, "close_visits": False}),
        ("manager", {"export_data": False}, {"export_data": False}),
        ("owner", {"cash_desk": False}, {"cash_desk": False}),
    ],
)
def test_the_migration_keeps_personal_exceptions(make_member, tenant_a, role, before, after):
    migration = import_module("core.migrations.0007_staff_minimal_view")
    membership = Membership.objects.get(user=make_member(tenant_a, role=role))
    membership.permission_overrides = before
    membership.save()

    migration.keep_exceptions(apps, None)

    membership.refresh_from_db()
    assert membership.permission_overrides == after
