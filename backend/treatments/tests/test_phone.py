"""The QR code and the client's own phone (TRT-6, ADR 014)."""

import datetime as dt

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from treatments.models import SignedForm, SigningSession, SigningStatus
from treatments.phone import COOKIE, WRONG_CODES_LIMIT
from treatments.signing import hash_token

from .conftest import CURRENT, forms_url, hand_over
from .test_signed_forms import NO_GUARDIAN, sign

pytestmark = pytest.mark.django_db

OPEN = reverse("signing-open")
UNLOCK = reverse("signing-unlock")
ME = reverse("auth-me")


@pytest.fixture(autouse=True)
def no_wrong_codes_yet():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def code(owner, visit):
    """Shows the code of the visit and returns its token."""

    def show():
        response = hand_over(owner, visit, "code")
        assert response.status_code == 200, response.json()
        return response.json()["url"].split("#")[1]

    return show


@pytest.fixture
def phone():
    return APIClient()


def scan(client, token):
    return client.post(OPEN, {"token": token}, format="json")


class TestOpeningTheCode:
    def test_the_phone_gets_the_form_without_a_login(self, phone, code):
        response = scan(phone, code())

        assert response.status_code == 200
        current = response.json()
        assert (current["state"], current["locked"], current["pin"]) == ("open", False, False)
        assert current["content"]["first_name"] == "Natalia"
        assert phone.get(CURRENT).json() == current

    def test_the_cookie_works_only_for_the_form(self, phone, code, visit):
        cookie = scan(phone, code()).cookies[COOKIE]

        assert (cookie["httponly"], cookie["samesite"]) == (True, "Strict")
        assert cookie["path"] == "/api/signing/"
        assert SigningSession.objects.get().cookie_hash == hash_token(cookie.value)
        assert phone.get(forms_url(visit)).status_code == 403
        assert phone.get(ME).status_code == 403
        assert phone.post(UNLOCK, {"pin": "1234"}, format="json").status_code == 403

    def test_the_cookie_is_only_sent_over_https_in_production(self, phone, code, settings):
        settings.SESSION_COOKIE_SECURE = True

        assert scan(phone, code()).cookies[COOKIE]["secure"] is True

    def test_the_client_signs_on_the_phone(self, phone, code, owner, visit):
        scan(phone, code())

        signed = sign(phone)

        assert (signed.status_code, signed.json()["state"]) == (200, "signed")
        assert phone.get(CURRENT).json()["content"] is None
        assert owner.get(forms_url(visit)).json()["state"] == "signed"
        form = SignedForm.objects.get()
        assert form.handed_over_by == form.signing.handed_over_by

    def test_without_a_parent(self, phone, code):
        scan(phone, code())

        assert phone.post(NO_GUARDIAN).json()["state"] == "no_guardian"

    def test_the_salon_sees_when_it_was_opened(self, phone, code, owner, visit):
        token = code()
        assert owner.get(forms_url(visit)).json()["waiting"]["opened_at"] is None
        scan(phone, token)

        assert owner.get(forms_url(visit)).json()["waiting"]["opened_at"]


class TestACodeThatDoesNotOpen:
    def test_a_second_browser(self, phone, code):
        token = code()
        scan(phone, token)

        second = APIClient()
        response = scan(second, token)

        assert (response.status_code, response.json()["state"]) == (409, "used")
        assert response.json()["content"] is None
        assert COOKIE not in second.cookies
        assert second.get(CURRENT).status_code == 403

    def test_the_same_browser_may_open_it_again(self, phone, code):
        token = code()
        scan(phone, token)

        assert scan(phone, token).status_code == 200

    def test_a_new_code_ends_the_previous_code_and_cookie(self, phone, code):
        first = code()
        scan(phone, first)
        second = code()

        assert phone.get(CURRENT).json()["state"] == "cancelled"
        assert sign(phone).status_code == 409
        assert scan(APIClient(), first).json()["state"] == "cancelled"
        assert scan(APIClient(), second).json()["state"] == "open"
        assert not SignedForm.objects.exists()

    def test_an_expired_code(self, phone, code):
        token = code()
        SigningSession.objects.update(expires_at=timezone.now() - dt.timedelta(seconds=1))

        response = scan(phone, token)

        assert (response.status_code, response.json()["state"]) == (409, "expired")
        assert response.json()["content"] is None

    def test_a_signed_form(self, phone, code):
        token = code()
        scan(phone, token)
        sign(phone)

        assert scan(APIClient(), token).json()["state"] == "signed"

    @pytest.mark.parametrize("token", ["", "wrong", "x" * 200])
    def test_a_wrong_code(self, phone, owner, visit, token):
        # On this device a form has no code, and no code must not find it.
        hand_over(owner, visit)

        assert scan(phone, token).status_code in (400, 404)
        assert SigningSession.objects.get().status == SigningStatus.WAITING

    def test_too_many_wrong_codes(self, phone, code):
        token = code()
        for _attempt in range(WRONG_CODES_LIMIT):
            assert scan(phone, "wrong").status_code == 404

        assert scan(phone, token).status_code == 429
        elsewhere = APIClient(REMOTE_ADDR="10.0.0.7")
        assert scan(elsewhere, token).status_code == 200


class TestABrowserWithALogin:
    def test_is_locked_as_on_this_device(self, api_client_for, tenant_a, code):
        tablet = api_client_for(tenant_a)

        response = scan(tablet, code())

        assert response.json()["locked"] is True
        assert COOKIE not in tablet.cookies
        assert tablet.get(ME).status_code == 423
        assert sign(tablet).json()["state"] == "signed"
        assert tablet.get(ME).status_code == 423

    def test_of_another_business_too(self, api_client_for, tenant_b, code):
        other = api_client_for(tenant_b)
        scan(other, code())

        assert other.get(ME).status_code == 423
        assert other.get(CURRENT).json()["content"]["first_name"] == "Natalia"

    def test_a_used_code_does_not_lock_it(self, api_client_for, tenant_a, phone, code):
        token = code()
        scan(phone, token)
        tablet = api_client_for(tenant_a)

        assert scan(tablet, token).json()["state"] == "used"
        assert tablet.get(ME).status_code == 200


@pytest.mark.parametrize(
    ("address", "works"),
    [
        ("https://app.zapisani.example", True),
        ("http://192.168.1.20:5173", True),
        ("http://localhost:5173", False),
        ("http://127.0.0.1:5173", False),
    ],
)
def test_the_dialog_knows_whether_a_phone_can_open_the_address(
    owner, visit, settings, address, works
):
    settings.FRONTEND_URL = address

    assert owner.get(forms_url(visit)).json()["code_works"] is works


def test_nobody_reads_a_form_without_a_code(phone, code):
    code()

    assert phone.get(CURRENT).status_code == 403
    phone.cookies[COOKIE] = "guess"
    assert phone.get(CURRENT).status_code == 403
    assert sign(phone).status_code == 403
