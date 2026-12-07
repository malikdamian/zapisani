from datetime import datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from core.models import Membership, Role
from core.tokens import invitation_token_generator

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
        "is_active": True,
        "status": "invited",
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


def test_owner_cannot_be_deactivated(owner_client):
    membership = Membership.objects.get(user=owner_client.user)

    response = owner_client.post(reverse("membership-deactivate", kwargs={"pk": membership.pk}))

    assert response.status_code == 400


def test_memberships_cannot_be_deleted(owner_client):
    membership = Membership.objects.get(user=owner_client.user)

    response = owner_client.delete(reverse("membership-detail", kwargs={"pk": membership.pk}))

    assert response.status_code == 405


# --- Permissions ------------------------------------------------------------------------------


@pytest.mark.parametrize("role", [Role.MANAGER, Role.RECEPTION, Role.STAFF])
def test_only_the_owner_manages_the_team(role, api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=role)

    assert client.get(reverse("membership-list")).status_code == 403
    assert invite(client).status_code == 403
