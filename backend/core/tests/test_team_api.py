from datetime import datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from core.models import Membership, Perm, Role
from core.tokens import invitation_token_generator
from staff.models import StaffMember

from .helpers import DEFAULT_PASSWORD, random_password, set_password_link

pytestmark = pytest.mark.django_db

User = get_user_model()
NEW_PASSWORD = random_password()
INVITE = {"email": "Ewa@Example.com", "first_name": "Ewa", "last_name": "Nowak", "role": "staff"}


def invite(client, **changes):
    return client.post(reverse("membership-list"), {**INVITE, **changes}, format="json")


def accept(link, password=NEW_PASSWORD):
    return APIClient().post(
        reverse("auth-set-password"),
        {"uid": link["uid"], "token": link["token"], "password": password},
        format="json",
    )


@pytest.fixture
def owner_client(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


# --- Invitations ------------------------------------------------------------------------------


def test_owner_invites_a_new_person(owner_client, tenant_a, mailoutbox):
    response = invite(owner_client)

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "email": "ewa@example.com",
        "first_name": "Ewa",
        "last_name": "Nowak",
        "role": "staff",
        "permissions": ["edit_own_schedule", "cash_desk", "manage_clients", "manage_own_bookings"],
        "is_active": True,
        "status": "invited",
        "staff_member": None,
    }
    user = User.objects.get(email="ewa@example.com")
    assert not user.has_usable_password()
    assert Membership.objects.get(user=user).tenant == tenant_a

    mail = mailoutbox[0]
    assert mail.to == ["ewa@example.com"]
    assert "Salon A" in mail.subject
    assert "7 dni" in mail.body
    assert "&amp;" not in mail.body


def test_invited_person_sets_a_password_and_logs_in(owner_client, mailoutbox):
    invite(owner_client)

    assert accept(set_password_link(mailoutbox[0])).status_code == 204

    client = APIClient()
    response = client.post(
        reverse("auth-login"),
        {"email": "ewa@example.com", "password": NEW_PASSWORD},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["role"] == "staff"


@pytest.mark.parametrize("days, status", [(6, 204), (8, 400)])
def test_invitation_link_is_valid_for_seven_days(
    days, status, owner_client, mailoutbox, monkeypatch
):
    invite(owner_client)
    later = datetime.now() + timedelta(days=days)
    monkeypatch.setattr(invitation_token_generator, "_now", lambda: later)

    assert accept(set_password_link(mailoutbox[0])).status_code == status


def test_inviting_a_person_with_an_account_sends_a_login_link(
    owner_client, make_member, tenant_a, tenant_b, mailoutbox
):
    old_password = random_password()
    existing = make_member(tenant_b, email="ewa@example.com", password=old_password)

    response = invite(owner_client)

    assert response.status_code == 201
    assert response.json()["status"] == "active"
    assert Membership.objects.filter(user=existing, tenant=tenant_a).exists()
    existing.refresh_from_db()
    assert existing.check_password(old_password)
    assert "http://app.test/login" in mailoutbox[0].body


def test_cannot_invite_a_team_member_twice(owner_client):
    invite(owner_client)

    response = invite(owner_client, email="EWA@example.com")

    assert response.status_code == 400
    assert "email" in response.json()


def test_cannot_invite_another_owner(owner_client):
    response = invite(owner_client, role="owner")

    assert response.status_code == 400
    assert "role" in response.json()


def test_resend_invitation_only_for_pending_invitations(owner_client, mailoutbox):
    pending = invite(owner_client).json()["id"]
    owner_membership = Membership.objects.get(user=owner_client.user)

    resend = reverse("membership-resend-invitation", kwargs={"pk": pending})
    assert owner_client.post(resend).status_code == 202
    assert len(mailoutbox) == 2

    resend_owner = reverse("membership-resend-invitation", kwargs={"pk": owner_membership.pk})
    assert owner_client.post(resend_owner).status_code == 400


# --- Deactivation -----------------------------------------------------------------------------


def test_owner_deactivates_and_reactivates_a_person(owner_client, make_member, tenant_a):
    person = make_member(tenant_a, role=Role.STAFF, email="ola@example.com")
    membership = Membership.objects.get(user=person)
    device = APIClient()
    device.force_login(person)

    response = owner_client.post(reverse("membership-deactivate", kwargs={"pk": membership.pk}))

    assert response.status_code == 200
    assert response.json()["status"] == "inactive"
    assert device.get(reverse("auth-me")).status_code == 403
    login = {"email": "ola@example.com", "password": DEFAULT_PASSWORD}
    assert APIClient().post(reverse("auth-login"), login, format="json").status_code == 403

    owner_client.post(reverse("membership-activate", kwargs={"pk": membership.pk}))
    assert device.get(reverse("auth-me")).status_code == 200


def test_memberships_cannot_be_deleted(owner_client):
    membership = Membership.objects.get(user=owner_client.user)

    response = owner_client.delete(reverse("membership-detail", kwargs={"pk": membership.pk}))

    assert response.status_code == 405


# --- Who may manage the team --------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, status", [(Role.MANAGER, 200), (Role.RECEPTION, 403), (Role.STAFF, 403)]
)
def test_managing_the_team_needs_manage_staff(role, status, api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=role)

    assert client.get(reverse("membership-list")).status_code == status


@pytest.mark.parametrize(
    "role, status", [(Role.MANAGER, 200), (Role.RECEPTION, 403), (Role.STAFF, 403)]
)
def test_role_defaults_need_manage_staff(role, status, api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=role)

    assert client.get(reverse("team-roles")).status_code == status


@pytest.mark.parametrize("client", [APIClient(), None], ids=["anonymous", "no-membership"])
def test_role_defaults_need_a_membership(client, api_client_for):
    client = client or api_client_for(None)

    assert client.get(reverse("team-roles")).status_code == 403


def test_manage_staff_can_be_given_to_anyone(api_client_for, tenant_a):
    # The new person gets the staff defaults, so the inviter needs them too.
    permissions = [
        Perm.EDIT_OWN_SCHEDULE,
        Perm.CASH_DESK,
        Perm.MANAGE_CLIENTS,
        Perm.MANAGE_OWN_BOOKINGS,
        Perm.MANAGE_STAFF,
    ]
    client = api_client_for(tenant_a, role=Role.RECEPTION, permissions=permissions)

    assert client.get(reverse("membership-list")).status_code == 200
    assert invite(client).status_code == 201


def test_manage_staff_can_be_taken_from_a_manager(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.MANAGER, permissions=[Perm.VIEW_FINANCE])

    assert client.get(reverse("membership-list")).status_code == 403
    assert invite(client).status_code == 403


def test_nobody_can_change_the_owner(api_client_for, make_member, tenant_a):
    manager = api_client_for(tenant_a, role=Role.MANAGER)
    owner = membership_of(make_member(tenant_a, role=Role.OWNER))

    assert patch(manager, owner, role="staff").status_code == 403
    assert (
        manager.post(reverse("membership-deactivate", kwargs={"pk": owner.pk})).status_code == 403
    )


def test_nobody_can_change_their_own_account(owner_client, api_client_for, tenant_a):
    manager = api_client_for(tenant_a, role=Role.MANAGER)
    own = membership_of(manager.user)

    assert patch(manager, own, role="staff").status_code == 403
    assert manager.post(reverse("membership-deactivate", kwargs={"pk": own.pk})).status_code == 403
    owner = membership_of(owner_client.user)
    assert (
        owner_client.post(reverse("membership-deactivate", kwargs={"pk": owner.pk})).status_code
        == 403
    )


# --- Roles and permissions --------------------------------------------------------------------


def patch(client, membership, **changes):
    url = reverse("membership-detail", kwargs={"pk": membership.pk})
    return client.patch(url, changes, format="json")


# A manager has every flag except deleting visits, which is for the owner.
OWNER_ONLY = {Perm.DELETE_BOOKINGS, Perm.REMOVE_CLIENT_DATA}
MANAGER_FLAGS = [perm.value for perm in Perm if perm not in OWNER_ONLY]


def membership_of(user) -> Membership:
    return Membership.objects.get(user=user)


def test_role_defaults_list_the_roles_a_person_can_be_given(owner_client):
    response = owner_client.get(reverse("team-roles"))

    assert response.json() == [
        {"role": "manager", "permissions": MANAGER_FLAGS},
        {
            "role": "reception",
            "permissions": [
                "edit_own_schedule",
                "view_all_schedules",
                "cash_desk",
                "manage_clients",
                "manage_own_bookings",
                "manage_all_bookings",
            ],
        },
        {
            "role": "staff",
            "permissions": [
                "edit_own_schedule",
                "cash_desk",
                "manage_clients",
                "manage_own_bookings",
            ],
        },
    ]


def test_owner_gives_a_person_an_extra_permission(owner_client, make_member, tenant_a):
    person = membership_of(make_member(tenant_a, role=Role.STAFF))

    response = patch(
        owner_client,
        person,
        permissions=[
            "edit_own_schedule",
            "cash_desk",
            "manage_clients",
            "manage_own_bookings",
            "view_finance",
        ],
    )

    assert response.status_code == 200
    assert response.json()["permissions"] == [
        "view_finance",
        "edit_own_schedule",
        "cash_desk",
        "manage_clients",
        "manage_own_bookings",
    ]
    person.refresh_from_db()
    assert person.permission_overrides == {"view_finance": True}


def test_a_new_role_resets_permissions_to_its_defaults(owner_client, make_member, tenant_a):
    person = membership_of(make_member(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_FINANCE]))

    response = patch(owner_client, person, role="manager")

    assert response.status_code == 200
    assert response.json()["role"] == "manager"
    assert response.json()["permissions"] == MANAGER_FLAGS


def test_role_and_permissions_change_together(owner_client, make_member, tenant_a):
    person = membership_of(make_member(tenant_a, role=Role.MANAGER))

    response = patch(owner_client, person, role="reception", permissions=[])

    assert response.json()["role"] == "reception"
    assert response.json()["permissions"] == []


def test_nobody_can_be_made_owner(owner_client, make_member, tenant_a):
    person = membership_of(make_member(tenant_a, role=Role.MANAGER))

    response = patch(owner_client, person, role="owner")

    assert response.status_code == 400
    assert "role" in response.json()


def test_memberships_cannot_be_replaced_with_put(owner_client, make_member, tenant_a):
    person = membership_of(make_member(tenant_a, role=Role.STAFF))
    url = reverse("membership-detail", kwargs={"pk": person.pk})

    assert owner_client.put(url, {"role": "staff"}, format="json").status_code == 405


@pytest.fixture
def manager_without_finance(api_client_for, tenant_a):
    permissions = set(Perm) - {Perm.VIEW_FINANCE, Perm.MANAGE_FINANCE}
    return api_client_for(tenant_a, role=Role.MANAGER, permissions=permissions)


def test_manager_changes_permissions_they_have(manager_without_finance, make_member, tenant_a):
    person = membership_of(make_member(tenant_a, role=Role.STAFF))

    response = patch(manager_without_finance, person, permissions=["manage_services"])

    assert response.status_code == 200
    assert response.json()["permissions"] == ["manage_services"]


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"permissions": ["edit_own_schedule", "view_finance"]}, id="flag"),
        pytest.param({"role": "manager"}, id="role-with-the-flag"),
    ],
)
def test_manager_cannot_give_permissions_they_do_not_have(
    changes, manager_without_finance, make_member, tenant_a
):
    person = membership_of(make_member(tenant_a, role=Role.STAFF))

    assert patch(manager_without_finance, person, **changes).status_code == 403
    person.refresh_from_db()
    assert (person.role, person.permission_overrides) == (Role.STAFF, {})


def test_manager_cannot_take_away_permissions_they_do_not_have(
    manager_without_finance, make_member, tenant_a
):
    person = membership_of(make_member(tenant_a, role=Role.MANAGER))

    assert patch(manager_without_finance, person, role="staff").status_code == 403


def test_manager_cannot_invite_a_role_with_permissions_they_do_not_have(manager_without_finance):
    assert invite(manager_without_finance, role="manager").status_code == 403
    assert invite(manager_without_finance, role="staff").status_code == 201


def test_the_team_shows_the_linked_staff_profile(owner_client, make_member, tenant_a):
    account = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa", membership=account)

    team = owner_client.get(reverse("membership-list")).json()

    assert {member["id"]: member["staff_member"] for member in team} == {
        owner_client.user.memberships.get().pk: None,
        account.pk: person.pk,
    }
