from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse
from rest_framework.test import APIClient

from core.models import Membership, Role, Tenant

from .helpers import random_password, set_password_link

pytestmark = pytest.mark.django_db


def create_tenant(*args) -> str:
    output = StringIO()
    call_command("create_tenant", *args, stdout=output)
    return output.getvalue()


def test_creates_a_business_and_invites_its_owner(mailoutbox):
    create_tenant("Salon Ola", "Ola@Example.com", "--first-name=Ola")

    tenant = Tenant.objects.get(slug="salon-ola")
    membership = Membership.objects.get(tenant=tenant)
    assert membership.role == Role.OWNER
    assert membership.user.email == "ola@example.com"
    assert not membership.user.has_usable_password()
    assert "Zapraszamy Cię do zespołu Salon Ola" in mailoutbox[0].body


def test_printed_link_lets_the_owner_set_a_password_and_log_in(mailoutbox):
    output = create_tenant("Salon Ola", "ola@example.com")
    link = set_password_link(SimpleNamespace(body=output))
    password = random_password()

    set_password = APIClient().post(
        reverse("auth-set-password"),
        {"uid": link["uid"], "token": link["token"], "password": password},
        format="json",
    )
    login = APIClient().post(
        reverse("auth-login"), {"email": "ola@example.com", "password": password}, format="json"
    )

    assert set_password.status_code == 204
    assert login.json()["role"] == "owner"


def test_a_person_with_an_account_becomes_the_owner(make_member, tenant_b, mailoutbox):
    user = make_member(tenant_b, role=Role.STAFF, email="ola@example.com")

    output = create_tenant("Salon Ola", "ola@example.com", "--slug=ola")

    assert Membership.objects.get(user=user, tenant__slug="ola").role == Role.OWNER
    assert "can log in" in output
    assert "http://app.test/login" in mailoutbox[0].body


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(("Salon A", "ola@example.com"), id="slug-taken"),
        pytest.param(("Salon Ola", "not-an-email"), id="bad-email"),
        pytest.param(("Salon Ola", "ola@example.com", "--slug=Not a slug"), id="bad-slug"),
    ],
)
def test_invalid_input_creates_nothing(args, tenant_a):
    with pytest.raises(CommandError):
        create_tenant(*args)

    assert list(Tenant.objects.all()) == [tenant_a]
