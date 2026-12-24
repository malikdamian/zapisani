"""Handing the form over and the lock of the device (TRT-3, ADR 014)."""

import datetime as dt
import re

import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils import timezone

from bookings.models import BookingStatus
from core.models import Membership, Perm, Role
from core.tests.helpers import DEFAULT_PASSWORD
from staff.models import StaffMember
from treatments.models import SigningSession, SigningStatus, TreatmentSettings
from treatments.signing import hash_token

from .conftest import (
    CONSENT,
    CURRENT,
    GUARDIAN_HEALTH,
    HEALTH,
    forms_url,
    hand_over,
    template_url,
)

pytestmark = pytest.mark.django_db

UNLOCK = reverse("signing-unlock")
SETTINGS = reverse("treatment-settings")
ME = reverse("auth-me")
PIN = "4821"


@pytest.fixture
def pin(owner):
    assert owner.patch(SETTINGS, {"signing_pin": PIN}, format="json").status_code == 200
    return PIN


class TestHandingOver:
    def test_the_forms_of_the_visit(self, owner, visit, laser):
        assert owner.get(forms_url(visit)).json() == {
            "state": "missing",
            "needed": [
                {
                    "version": laser["current"]["id"],
                    "name": "Epilacja laserowa",
                    "previous_on": None,
                }
            ],
            "signed": [],
            "waiting": None,
            "may_hand_over": True,
            "code_works": True,
            "has_signing_pin": False,
            "missing_salon_data": [],
        }

    @pytest.mark.parametrize("mode", ["device", "code"])
    def test_not_while_the_salons_data_in_the_form_is_empty(
        self, owner, fill_salon_data, visit, common, add_template, price_list, mode
    ):
        fill_salon_data()
        privacy = {"type": "text", "id": "privacy", "text": "Dane ma {salon}, {adres_salonu}."}
        blocks = [privacy, HEALTH, GUARDIAN_HEALTH]
        owner.patch(template_url(common["id"]), {"blocks": blocks}, format="json")
        assert owner.post(template_url(common["id"], "publish")).status_code == 200
        call = {"type": "advice", "id": "call", "when": "after", "items": ["Tel. {telefon_salonu}"]}
        add_template(blocks=[call, CONSENT], services=[price_list.legs.pk], published=True)
        fill_salon_data(address="", phone="")

        response = hand_over(owner, visit, mode)

        assert response.status_code == 400
        assert response.json()["detail"] == (
            "Brak w ustawieniach wiadomości: adres salonu, telefon salonu."
        )
        missing = owner.get(forms_url(visit)).json()["missing_salon_data"]
        assert missing == ["adres_salonu", "telefon_salonu"]
        assert not SigningSession.objects.exists()

        fill_salon_data()

        assert owner.get(forms_url(visit)).json()["missing_salon_data"] == []
        assert hand_over(owner, visit, mode).status_code == 200

    def test_says_whether_the_salon_has_a_pin(self, api_client_for, tenant_a, visit, laser, pin):
        reception = api_client_for(tenant_a, role=Role.RECEPTION)

        assert reception.get(forms_url(visit)).json()["has_signing_pin"] is True

    def test_two_services_with_one_template_need_one_form(
        self, owner, add_visit, laser, price_list
    ):
        visit = add_visit(0, price_list.legs, price_list.armpits, price_list.henna)

        assert len(owner.get(forms_url(visit)).json()["needed"]) == 1

    def test_a_code_has_a_token_that_is_stored_hashed(self, owner, visit):
        response = hand_over(owner, visit, "code")

        assert response.status_code == 200
        address, token = response.json()["url"].split("#")
        assert address == "http://app.test/karta"
        session = SigningSession.objects.get()
        assert len(token) >= 40
        assert session.token_hash == hash_token(token)
        assert (session.mode, session.handed_over_by) == ("code", owner.user)
        minutes = (session.expires_at - timezone.now()).total_seconds() / 60
        assert 29 < minutes <= 30
        assert owner.get(forms_url(visit)).json()["waiting"]["mode"] == "code"
        # Only the other device gets the form.
        assert owner.get(ME).status_code == 200

    def test_a_new_hand_over_ends_the_previous_one(self, owner, visit):
        hand_over(owner, visit, "code")
        hand_over(owner, visit, "code")

        states = list(SigningSession.objects.values_list("status", flat=True))
        assert states == [SigningStatus.CANCELLED, SigningStatus.WAITING]

    def test_cancelling(self, owner, visit):
        hand_over(owner, visit, "code")

        response = owner.post(forms_url(visit, "-cancel"))

        assert response.json()["waiting"] is None
        assert SigningSession.objects.get().status == SigningStatus.CANCELLED

    def test_an_expired_form_does_not_wait(self, owner, visit):
        hand_over(owner, visit, "code")
        SigningSession.objects.update(expires_at=timezone.now() - dt.timedelta(seconds=1))

        assert owner.get(forms_url(visit)).json()["waiting"] is None

    @pytest.mark.parametrize(
        ("days", "status", "message"),
        [
            (-1, BookingStatus.CONFIRMED, "Kartę podpisuje się w dniu wizyty."),
            (1, BookingStatus.COMPLETED, "Kartę podpisuje się w dniu wizyty."),
            (0, BookingStatus.CANCELLED_CLIENT, "Ta wizyta się nie odbywa."),
        ],
    )
    def test_only_on_the_day_of_a_visit_that_takes_place(
        self, owner, add_visit, laser, days, status, message
    ):
        response = hand_over(owner, add_visit(days, status=status))

        assert response.status_code == 400
        assert response.json() == {"detail": message}
        assert owner.get(ME).status_code == 200

    def test_a_visit_without_forms(self, owner, add_visit, laser, price_list):
        response = hand_over(owner, add_visit(0, price_list.henna))

        assert response.json() == {
            "detail": "Żadna usługa z tej wizyty nie ma zatwierdzonej karty."
        }

    def test_the_common_part_has_to_be_approved(self, owner, add_template, add_visit, price_list):
        add_template(services=[price_list.legs.pk], published=True)

        response = hand_over(owner, add_visit(0))

        assert response.json() == {
            "detail": "Najpierw zatwierdź w Ustawieniach wspólną część kart."
        }


class TestWhoHandsOver:
    @pytest.fixture
    def as_basia(self, api_client_for, tenant_a, basia):
        def make(*permissions):
            client = api_client_for(tenant_a, role=Role.STAFF, permissions=list(permissions))
            basia.membership = Membership.objects.get(user=client.user)
            basia.save()
            return client

        return make

    @pytest.mark.parametrize("flag", [Perm.TREATMENT_RECORDS, Perm.MANAGE_OWN_BOOKINGS])
    def test_own_visit_with_one_of_the_flags(self, as_basia, visit, flag):
        client = as_basia(flag)

        assert client.get(forms_url(visit)).json()["may_hand_over"] is True
        assert hand_over(client, visit, "code").status_code == 200

    def test_staff_without_flags_only_see_the_state(self, as_basia, visit):
        client = as_basia()

        assert client.get(forms_url(visit)).json()["may_hand_over"] is False
        assert hand_over(client, visit).status_code == 403
        assert client.post(forms_url(visit, "-cancel")).status_code == 403

    def test_reception(self, api_client_for, tenant_a, visit):
        client = api_client_for(tenant_a, role=Role.RECEPTION)

        assert hand_over(client, visit, "code").status_code == 200

    def test_visits_of_others_are_closed(self, as_basia, add_visit, laser, tenant_a):
        dorota = StaffMember.objects.create(tenant=tenant_a, first_name="Dorota")
        client = as_basia(Perm.TREATMENT_RECORDS, Perm.MANAGE_OWN_BOOKINGS)

        assert hand_over(client, add_visit(0, person=dorota)).status_code == 404

    def test_whoever_only_watches_visits_cannot(self, as_basia, add_visit, laser, tenant_a):
        dorota = StaffMember.objects.create(tenant=tenant_a, first_name="Dorota")
        client = as_basia(Perm.VIEW_ALL_BOOKINGS, Perm.MANAGE_OWN_BOOKINGS)

        assert hand_over(client, add_visit(0, person=dorota)).status_code == 403


def every_address():
    """Every address of the app, with 1 for the arguments."""

    def walk(patterns, prefix):
        for pattern in patterns:
            text = prefix + str(pattern.pattern)
            if isinstance(pattern, URLResolver):
                yield from walk(pattern.url_patterns, text)
            elif isinstance(pattern, URLPattern) and "format" not in text:
                yield "/" + _plain(text)

    return sorted(set(walk(get_resolver().url_patterns, "")))


def _plain(route):
    route = re.sub(r"\(\?P<\w+>[^)]*\)", "1", route)
    route = re.sub(r"<[^>]+>", "1", route)
    return route.replace("^", "").replace("$", "").replace("\\Z", "")


class TestTheLock:
    @pytest.fixture
    def locked(self, owner, visit, pin):
        assert hand_over(owner, visit).status_code == 200
        return owner

    def test_every_other_address_is_refused(self, locked):
        addresses = [
            path
            for path in every_address()
            if not path.startswith(("/api/signing/", "/api/auth/csrf/"))
        ]
        # The check itself: it has to find the whole API.
        assert len(addresses) > 150
        assert {ME, reverse("auth-login"), reverse("auth-logout"), "/api/clients/"} <= set(
            addresses
        )

        for path in [*addresses, "/admin/", "/", "/api/no-such-address/"]:
            for method in ("get", "post", "patch", "delete"):
                response = getattr(locked, method)(path)
                assert response.status_code == 423, f"{method} {path}"
        assert locked.get(ME).json()["code"] == "locked"

    def test_other_logins_of_the_person_stay_open(self, locked, client):
        client.force_login(locked.user)

        assert client.get(ME).status_code == 200

    def test_the_form_stays_reachable(self, locked):
        current = locked.get(CURRENT).json()

        assert (current["state"], current["locked"], current["pin"]) == ("open", True, True)

    def test_the_lock_stays_after_the_form_ends(self, locked, visit):
        SigningSession.objects.update(expires_at=timezone.now())
        assert locked.get(CURRENT).json()["state"] == "expired"

        SigningSession.objects.update(status=SigningStatus.CANCELLED)
        assert locked.get(CURRENT).json()["state"] == "cancelled"
        assert locked.get(ME).status_code == 423

    def test_the_pin_unlocks(self, locked):
        assert locked.post(UNLOCK, {"pin": PIN}).status_code == 204

        assert locked.get(ME).status_code == 200
        assert locked.get(CURRENT).status_code == 404

    def test_after_five_wrong_pins_only_the_password_works(self, locked):
        messages = [locked.post(UNLOCK, {"pin": "0000"}).json()["pin"][0] for _ in range(5)]

        assert messages[0] == "Zły PIN. Zostały 4 próby."
        assert messages[3] == "Zły PIN. Została 1 próba."
        assert messages[4] == "Zły PIN. Teraz działa tylko Twoje hasło."
        assert locked.post(UNLOCK, {"pin": PIN}).status_code == 400
        assert locked.get(CURRENT).json()["pin"] is False
        assert locked.get(ME).status_code == 423

        assert locked.post(UNLOCK, {"password": "wrong"}).status_code == 400
        assert locked.get(ME).status_code == 423
        assert locked.post(UNLOCK, {"password": DEFAULT_PASSWORD}).status_code == 204
        assert locked.get(ME).status_code == 200

    def test_guessing_the_password_is_limited(self, locked, settings):
        settings.LOGIN_FAILURE_LIMIT = 2
        for _ in range(2):
            locked.post(UNLOCK, {"password": "wrong"})

        response = locked.post(UNLOCK, {"password": DEFAULT_PASSWORD})

        assert response.status_code == 400
        assert "15 minut" in response.json()["password"][0]

    def test_without_a_pin_the_password_unlocks(self, owner, visit):
        hand_over(owner, visit)

        assert owner.get(CURRENT).json()["pin"] is False
        assert owner.post(UNLOCK, {"pin": ""}).status_code == 400
        assert owner.post(UNLOCK, {"pin": "1234"}).status_code == 400
        assert owner.post(UNLOCK, {"password": DEFAULT_PASSWORD}).status_code == 204

    def test_an_ended_login_can_log_in_again(self, locked):
        locked.user.set_password("something-else-1")
        locked.user.save()

        # Nobody is logged in here any more, so there is nothing to lock.
        assert locked.get(ME).status_code == 403

    def test_without_a_form_there_is_nothing_to_unlock(self, owner, client):
        assert owner.get(CURRENT).status_code == 404
        assert owner.post(UNLOCK, {"pin": PIN}).status_code == 404
        assert client.get(CURRENT).status_code == 403


class TestThePin:
    def test_is_stored_hashed_and_never_shown(self, owner, pin):
        stored = TreatmentSettings.objects.get().signing_pin
        shown = owner.get(SETTINGS).json()

        assert PIN not in stored
        assert shown["has_signing_pin"] is True
        assert "signing_pin" not in shown

    @pytest.mark.parametrize("wrong", ["123", "1234567", "12a4", "١٢٣٤"])
    def test_has_4_to_6_digits(self, owner, wrong):
        response = owner.patch(SETTINGS, {"signing_pin": wrong}, format="json")

        assert response.status_code == 400
        assert list(response.json()) == ["signing_pin"]

    def test_can_be_turned_off(self, owner, pin):
        response = owner.patch(SETTINGS, {"signing_pin": ""}, format="json")

        assert response.json()["has_signing_pin"] is False

    def test_needs_manage_settings(self, api_client_for, tenant_a):
        client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SERVICES])

        assert client.patch(SETTINGS, {"signing_pin": PIN}, format="json").status_code == 403


def test_a_version_approved_later_does_not_change_the_open_form(owner, visit, laser):
    hand_over(owner, visit, "code")
    owner.patch(template_url(laser["id"]), {"blocks": [CONSENT]}, format="json")
    owner.post(template_url(laser["id"], "publish"))

    assert [v.number for v in SigningSession.objects.get().versions.all()] == [1]
