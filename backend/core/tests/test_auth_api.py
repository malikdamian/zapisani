from datetime import datetime, timedelta

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from core.models import Membership, Perm, Role
from core.tokens import password_reset_token_generator

from .helpers import DEFAULT_PASSWORD, random_password, set_password_link

pytestmark = pytest.mark.django_db

PASSWORD = DEFAULT_PASSWORD
NEW_PASSWORD = random_password()


def login(client, email, password=PASSWORD):
    return client.post(reverse("auth-login"), {"email": email, "password": password}, format="json")


@pytest.fixture
def owner(make_member, tenant_a):
    return make_member(tenant_a, role=Role.OWNER, email="anna@example.com", first_name="Anna")


# --- CSRF -------------------------------------------------------------------------------------


def test_csrf_endpoint_sets_cookie():
    response = APIClient().get(reverse("auth-csrf"))

    assert response.status_code == 204
    assert "csrftoken" in response.cookies


def test_login_requires_csrf_token(owner):
    client = APIClient(enforce_csrf_checks=True)

    assert login(client, owner.email).status_code == 403

    token = client.get(reverse("auth-csrf")).cookies["csrftoken"].value
    client.credentials(HTTP_X_CSRFTOKEN=token)
    assert login(client, owner.email).status_code == 200


# --- Login, me, logout ------------------------------------------------------------------------


def test_login_returns_user_business_and_role(owner, tenant_a):
    client = APIClient()

    response = login(client, "ANNA@example.com")

    assert response.status_code == 200
    assert response.json() == {
        "id": owner.id,
        "email": "anna@example.com",
        "first_name": "Anna",
        "last_name": "",
        "role": "owner",
        "permissions": [perm.value for perm in Perm],
        "tenant": {"id": tenant_a.id, "name": "Salon A", "slug": "salon-a"},
        "staff_member": None,
    }
    assert client.get(reverse("auth-me")).status_code == 200


def test_a_person_changes_only_their_own_name(owner):
    client = APIClient()
    login(client, owner.email)

    response = client.patch(
        reverse("auth-me"),
        {"first_name": " Anna Maria ", "last_name": "Nowak", "email": "x@example.com"},
        format="json",
    )
    only_last = client.patch(reverse("auth-me"), {"last_name": ""}, format="json")
    too_long = client.patch(reverse("auth-me"), {"first_name": "A" * 151}, format="json")

    assert response.status_code == 200
    assert (response.json()["first_name"], response.json()["last_name"]) == ("Anna Maria", "Nowak")
    assert (only_last.json()["first_name"], only_last.json()["last_name"]) == ("Anna Maria", "")
    assert too_long.status_code == 400
    owner.refresh_from_db()
    assert owner.email == "anna@example.com"
    assert (owner.first_name, owner.last_name) == ("Anna Maria", "")
    assert APIClient().patch(reverse("auth-me"), {"first_name": "X"}).status_code == 403


def test_wrong_password_and_unknown_email_give_the_same_answer(owner):
    wrong_password = login(APIClient(), owner.email, "wrong")
    unknown_email = login(APIClient(), "nobody@example.com", "wrong")

    assert wrong_password.status_code == unknown_email.status_code == 400
    assert wrong_password.json() == unknown_email.json()


def test_login_without_active_membership_is_refused(owner):
    Membership.objects.filter(user=owner).update(is_active=False)

    assert login(APIClient(), owner.email).status_code == 403


def test_deactivated_user_cannot_log_in(owner):
    owner.is_active = False
    owner.save()

    assert login(APIClient(), owner.email).status_code == 400


def test_logout_ends_the_session(owner):
    client = APIClient()
    login(client, owner.email)

    assert client.post(reverse("auth-logout")).status_code == 204
    assert client.get(reverse("auth-me")).status_code == 403


def test_me_requires_login():
    assert APIClient().get(reverse("auth-me")).status_code == 403


def test_me_shows_the_person_linked_to_the_account(owner, tenant_a):
    from staff.models import StaffMember

    person = StaffMember.objects.create(
        tenant=tenant_a, first_name="Anna", membership=Membership.objects.get(user=owner)
    )
    client = APIClient()
    client.force_login(owner)

    assert client.get(reverse("auth-me")).json()["staff_member"] == person.pk


def test_deactivation_ends_access_of_a_logged_in_person(owner):
    client = APIClient()
    login(client, owner.email)

    Membership.objects.filter(user=owner).update(is_active=False)

    assert client.get(reverse("auth-me")).status_code == 403


def test_one_person_can_be_logged_in_on_several_devices(owner):
    devices = [APIClient() for _ in range(5)]
    for device in devices:
        assert login(device, owner.email).status_code == 200

    devices[0].post(reverse("auth-logout"))

    assert devices[0].get(reverse("auth-me")).status_code == 403
    for device in devices[1:]:
        assert device.get(reverse("auth-me")).status_code == 200


# --- Failed login throttling ------------------------------------------------------------------


def test_login_is_locked_after_five_failures_even_with_the_right_password(owner, settings):
    for _ in range(settings.LOGIN_FAILURE_LIMIT):
        assert login(APIClient(), owner.email, "wrong").status_code == 400

    assert login(APIClient(), owner.email).status_code == 429


def test_successful_login_resets_the_failure_counter(owner, settings):
    for _ in range(settings.LOGIN_FAILURE_LIMIT - 1):
        login(APIClient(), owner.email, "wrong")
    assert login(APIClient(), owner.email).status_code == 200

    for _ in range(settings.LOGIN_FAILURE_LIMIT - 1):
        login(APIClient(), owner.email, "wrong")
    assert login(APIClient(), owner.email).status_code == 200


def test_many_failures_from_one_address_lock_other_emails_too(owner, settings):
    for number in range(settings.LOGIN_FAILURE_LIMIT_PER_IP):
        login(APIClient(), f"guess{number}@example.com", "wrong")

    assert login(APIClient(), owner.email).status_code == 429


@pytest.fixture
def behind_caddy(settings):
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}


def visitor(address):
    return APIClient(REMOTE_ADDR="172.18.0.2", HTTP_X_FORWARDED_FOR=address)


def test_failures_of_one_visitor_behind_the_proxy_do_not_lock_the_others(
    owner, settings, behind_caddy
):
    for number in range(settings.LOGIN_FAILURE_LIMIT_PER_IP):
        login(visitor("203.0.113.5"), f"guess{number}@example.com", "wrong")

    assert login(visitor("203.0.113.5"), owner.email).status_code == 429
    assert login(visitor("203.0.113.6"), owner.email).status_code == 200


def test_a_forged_address_does_not_avoid_the_lock(owner, settings, behind_caddy):
    for number in range(settings.LOGIN_FAILURE_LIMIT_PER_IP):
        login(visitor(f"8.8.8.{number}, 203.0.113.5"), f"guess{number}@example.com", "wrong")

    assert login(visitor("8.8.8.99, 203.0.113.5"), owner.email).status_code == 429


def test_without_a_proxy_the_header_is_ignored(owner, settings):
    for number in range(settings.LOGIN_FAILURE_LIMIT_PER_IP):
        login(visitor(f"8.8.8.{number}"), f"guess{number}@example.com", "wrong")

    assert login(visitor("8.8.8.99"), owner.email).status_code == 429


# --- Password reset ---------------------------------------------------------------------------


def request_reset(email, client=None):
    return (client or APIClient()).post(
        reverse("auth-password-reset"), {"email": email}, format="json"
    )


def set_password(uid, token, password=NEW_PASSWORD):
    return APIClient().post(
        reverse("auth-set-password"),
        {"uid": uid, "token": token, "password": password},
        format="json",
    )


def test_password_reset_sends_a_link(owner, mailoutbox):
    assert request_reset("Anna@Example.com").status_code == 202

    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert mail.to == ["anna@example.com"]
    assert "24 godziny" in mail.body
    assert set_password_link(mail)["url"].startswith("http://app.test/set-password?uid=")


@pytest.mark.parametrize("case", ["unknown", "no_membership"])
def test_password_reset_answers_the_same_without_sending(case, owner, mailoutbox):
    if case == "no_membership":
        Membership.objects.filter(user=owner).update(is_active=False)
    email = "nobody@example.com" if case == "unknown" else owner.email

    assert request_reset(email).status_code == 202
    assert mailoutbox == []


def test_reset_link_sets_a_new_password_once(owner, mailoutbox):
    request_reset(owner.email)
    link = set_password_link(mailoutbox[0])

    assert set_password(link["uid"], link["token"]).status_code == 204
    assert login(APIClient(), owner.email, NEW_PASSWORD).status_code == 200
    assert set_password(link["uid"], link["token"], random_password()).status_code == 400


def test_reset_link_expires_after_24_hours(owner, mailoutbox, monkeypatch):
    request_reset(owner.email)
    link = set_password_link(mailoutbox[0])
    later = datetime.now() + timedelta(hours=24, minutes=1)
    monkeypatch.setattr(password_reset_token_generator, "_now", lambda: later)

    assert set_password(link["uid"], link["token"]).status_code == 400


def test_set_password_checks_password_rules(owner, mailoutbox):
    request_reset(owner.email)
    link = set_password_link(mailoutbox[0])

    response = set_password(link["uid"], link["token"], "12345678")

    assert response.status_code == 400
    assert "password" in response.json()


@pytest.mark.parametrize("uid, token", [("bad", "bad-token"), ("MQ", "1-abc")])
def test_set_password_rejects_invalid_links(uid, token, owner):
    assert set_password(uid, token).status_code == 400


def test_new_password_logs_out_other_devices(owner, mailoutbox):
    device = APIClient()
    login(device, owner.email)

    request_reset(owner.email)
    link = set_password_link(mailoutbox[0])
    set_password(link["uid"], link["token"])

    assert device.get(reverse("auth-me")).status_code == 403


def test_password_reset_requests_are_rate_limited(owner):
    client = APIClient()
    statuses = [request_reset(owner.email, client).status_code for _ in range(6)]

    assert statuses == [202] * 5 + [429]
