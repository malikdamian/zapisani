"""The code from an SMS and the remembered phone (ONL-6, ADR 017)."""

import datetime as dt
import json
import re

import httpx
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from clients.merge import merge_clients
from clients.removal import remove_client_data
from core.models import Role
from messaging import providers
from messaging.models import Message, MessageKind, MessageStatus
from messaging.providers import FakeSmsProvider, SmsError
from messaging.sms_text import count_sms
from online import turnstile
from online.models import OnlineBookingSettings, PhoneCheck, RememberedPhone
from online.phone_checks import COOKIE, code_text
from online.tasks import delete_old_phone_checks

pytestmark = pytest.mark.django_db

PHONE = "+48601234567"


def url(name: str, salon: str = "salon-a", **kwargs) -> str:
    return reverse(f"online-{name}", kwargs={"salon": salon, **kwargs})


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """The SMS that went out. Everybody passes for a person."""
    monkeypatch.setattr("online.turnstile.is_person", lambda token, ip: token == "person")
    providers.outbox.clear()
    yield providers.outbox
    providers.outbox.clear()


@pytest.fixture
def browser(page):
    return APIClient()


def ask(client, phone="601 234 567", token="person", salon="salon-a"):
    data = {"phone": phone, "turnstile_token": token}
    return client.post(url("phone-checks", salon), data, format="json")


def last_code() -> str:
    return str(re.findall(r"\b\d{6}\b", providers.outbox[-1].text)[0])


def confirm(client, check, code=None, remember=True, salon="salon-a"):
    address = url("phone-check-confirm", salon, check_id=check)
    return client.post(address, {"code": code or last_code(), "remember": remember}, format="json")


def prove(client, **options):
    response = confirm(client, ask(client).json()["id"], **options)
    assert response.status_code == 200
    return response


def me(client) -> dict[str, str]:
    data: dict[str, str] = client.get(url("me")).json()
    return data


NOBODY = {"phone": "", "first_name": "", "last_name": ""}


# The code


def test_the_code_goes_at_once_and_the_log_does_not_show_it(browser, page):
    response = ask(browser)

    assert response.status_code == 201
    assert set(response.json()) == {"id", "expires_at"}
    code = last_code()
    assert providers.outbox[0].to == PHONE
    assert providers.outbox[0].text == (
        f"Kod do rezerwacji online: {code}. Wazny 10 minut. Salon A\n@umow.test #{code}"
    )
    message = Message.objects.get()
    assert (message.kind, message.status) == (MessageKind.PHONE_CODE, MessageStatus.SENT)
    assert (message.client, message.recipient, message.parts) == (None, PHONE, 1)
    kept = json.dumps(list(Message.history.values()), default=str) + str(message.__dict__)
    assert code not in kept
    assert code not in str(PhoneCheck.objects.values().get())


def test_the_longest_salon_name_still_fits_one_sms(tenant_a, settings):
    settings.BOOKING_PAGE_URL = "https://umow.a-rather-long-domain-name.pl"
    tenant_a.name = "Żółty Salon Kosmetyczny " * 8

    assert count_sms(code_text(tenant_a, "123456")).parts == 1


def test_a_known_an_unknown_and_a_blocked_number_get_the_same_answer(browser, page):
    page.zofia.phone = PHONE
    page.zofia.save()
    page.iwona.phone = "+48602222222"
    page.iwona.online_blocked_at = timezone.now()
    page.iwona.online_block_reason = "Nie przychodzi"
    page.iwona.save()
    answers = []
    for phone in (PHONE, "602222222", "603333333"):
        response = ask(APIClient(), phone)
        answers.append((response.status_code, set(response.json()), sorted(response.headers)))

    assert answers[0] == answers[1] == answers[2]
    # Nor does the right code tell her that the salon knows the number.
    data = confirm(browser, ask(browser).json()["id"]).json()
    assert data == {"phone": PHONE, "first_name": "", "last_name": ""}


@pytest.mark.parametrize("phone", ["", "123", "+49 151 23456789", "0048 60123456", "abc"])
def test_only_polish_numbers_get_a_code(browser, sent, phone):
    response = ask(browser, phone)

    assert response.status_code == 400
    assert "phone" in response.json()
    assert not sent


def test_a_robot_gets_no_code(browser, sent):
    response = ask(browser, token="robot")

    assert (response.status_code, response.json()["code"]) == (400, "not_a_person")
    assert not sent


def test_a_number_gets_three_codes_in_an_hour(browser, sent):
    codes = [ask(browser).status_code for _ in range(4)]

    assert codes == [201, 201, 201, 429]
    assert ask(browser).json()["code"] == "phone_limit"
    assert ask(browser, "602 222 222").status_code == 201
    PhoneCheck.objects.update(created_at=timezone.now() - dt.timedelta(minutes=61))
    assert ask(browser).status_code == 201
    assert len(sent) == 5


def test_the_salon_pays_only_for_its_number_of_codes_a_day(browser, page, sent, api_client_for):
    page.online.daily_sms_codes = 2
    page.online.save()
    owner = api_client_for(page.tenant, role=Role.OWNER)

    def used_up() -> bool:
        return bool(owner.get(reverse("messaging-summary")).json()["booking_codes_used_up"])

    assert ask(browser, "601111111").status_code == 201
    assert not used_up()
    assert ask(browser, "602222222").status_code == 201
    response = ask(browser, "603333333")

    assert (response.status_code, response.json()["code"]) == (429, "daily_limit")
    assert len(sent) == 2
    assert used_up()
    PhoneCheck.objects.update(created_at=timezone.now() - dt.timedelta(days=1))
    assert not used_up()
    assert ask(browser, "603333333").status_code == 201


def test_a_code_that_was_not_sent_uses_up_no_limit(browser, monkeypatch):
    broken = FakeSmsProvider(SmsError("SMSAPI error 13", code=13, permanent=True))
    monkeypatch.setattr("online.phone_checks.get_sms_provider", lambda: broken)

    response = ask(browser)

    assert (response.status_code, response.json()["code"]) == (503, "not_sent")
    assert "SMSAPI" not in response.json()["detail"]
    assert not PhoneCheck.objects.exists()
    assert Message.objects.get().status == MessageStatus.FAILED


def test_five_wrong_codes_end_the_check(browser):
    check = ask(browser).json()["id"]
    right = last_code()
    wrong = "000000" if right != "000000" else "111111"

    answers = [confirm(browser, check, wrong).json()["code"] for _ in range(5)]

    assert answers == ["wrong_code"] * 4 + ["code_ended"]
    assert confirm(browser, check, right).json()["code"] == "code_ended"
    assert me(browser) == NOBODY


def test_a_code_works_once_and_for_ten_minutes(browser):
    check = ask(browser).json()["id"]
    assert confirm(browser, check).status_code == 200
    assert confirm(APIClient(), check).json()["code"] == "code_ended"

    late = ask(browser).json()["id"]
    PhoneCheck.objects.filter(pk=late).update(expires_at=timezone.now())
    assert confirm(browser, late).json()["code"] == "code_ended"


def test_a_code_of_another_salon_does_not_work(browser, tenant_b):
    OnlineBookingSettings.objects.create(tenant=tenant_b, is_enabled=True)
    check = ask(browser).json()["id"]

    assert confirm(browser, check, salon="salon-b").json()["code"] == "code_ended"


@pytest.mark.parametrize("code", ["12345", "1234567", "abcdef", "١٢٣٤٥٦", ""])
def test_a_code_is_six_digits(browser, code):
    check = ask(browser).json()["id"]
    address = url("phone-check-confirm", check_id=check)

    assert "code" in browser.post(address, {"code": code}, format="json").json()
    assert PhoneCheck.objects.get().tries == 0


# The remembered phone


def test_a_remembered_phone_needs_no_new_code(browser, page):
    response = prove(browser)

    cookie = response.cookies[COOKIE]
    assert (cookie["httponly"], cookie["samesite"], cookie["path"]) == (
        True,
        "Lax",
        "/api/public/salon-a/",
    )
    assert cookie["max-age"] == 183 * 24 * 3600
    assert cookie.value not in str(RememberedPhone.objects.values().get())
    assert me(browser)["phone"] == PHONE
    assert me(APIClient()) == NOBODY


def test_every_visit_to_the_page_starts_the_six_months_again(browser):
    prove(browser)
    soon = timezone.now() + dt.timedelta(days=1)
    RememberedPhone.objects.update(expires_at=soon)

    response = browser.get(url("me"))

    assert response.cookies[COOKIE]["max-age"] == 183 * 24 * 3600
    assert RememberedPhone.objects.get().expires_at > soon + dt.timedelta(days=100)
    RememberedPhone.objects.update(expires_at=timezone.now())
    assert me(browser) == NOBODY


def test_without_remembering_the_proof_ends_with_the_browser(browser):
    cookie = prove(browser, remember=False).cookies[COOKIE]

    assert cookie["max-age"] == ""
    limit = RememberedPhone.objects.get().expires_at
    assert limit <= timezone.now() + dt.timedelta(minutes=30)
    # Reading the page does not make it longer.
    assert me(browser)["phone"] == PHONE
    assert RememberedPhone.objects.get().expires_at == limit


def test_logging_out_ends_it_on_the_server(browser):
    token = prove(browser).cookies[COOKIE].value

    response = browser.post(url("logout"))

    assert response.status_code == 204
    assert not RememberedPhone.objects.exists()
    thief = APIClient()
    thief.cookies[COOKIE] = token
    assert me(thief) == NOBODY


def test_a_new_code_replaces_the_phone_of_this_browser(browser):
    prove(browser)
    confirm(browser, ask(browser, "602222222").json()["id"])

    assert me(browser)["phone"] == "+48602222222"
    assert RememberedPhone.objects.count() == 1


def test_a_phone_is_remembered_for_one_salon(browser, tenant_b):
    OnlineBookingSettings.objects.create(tenant=tenant_b, is_enabled=True)
    token = prove(browser).cookies[COOKIE].value
    other = APIClient()
    other.cookies[COOKIE] = token

    assert other.get(url("me", "salon-b")).json() == NOBODY


@pytest.fixture
def her_phone(browser, page) -> RememberedPhone:
    """Zofia booked from this browser before."""
    page.zofia.phone = PHONE
    page.zofia.save()
    prove(browser)
    phone = RememberedPhone.objects.get()
    phone.client = page.zofia
    phone.save()
    return phone


def test_the_page_greets_a_client_who_booked_from_this_browser(browser, her_phone):
    assert me(browser) == {"phone": PHONE, "first_name": "Zofia", "last_name": "Lis"}


def test_a_changed_number_ends_the_remembered_phone(browser, page, her_phone):
    page.zofia.phone = "+48609999999"
    page.zofia.save()

    assert me(browser) == NOBODY
    assert not RememberedPhone.objects.exists()


def test_a_merged_card_keeps_the_remembered_phone(browser, page, her_phone):
    page.iwona.phone = PHONE
    page.iwona.save()

    merge_clients(page.iwona, page.zofia, [])

    assert me(browser) == {"phone": PHONE, "first_name": "Iwona", "last_name": "Wrona"}


def test_removing_her_data_ends_it_and_clears_the_codes(browser, page, her_phone, make_member):
    user = make_member(page.tenant)
    ask(APIClient(), "602222222")

    remove_client_data(page.zofia, user=user, requested_on=timezone.localdate())

    assert me(browser) == NOBODY
    assert [check.phone for check in PhoneCheck.objects.all()] == ["+48602222222"]
    kept = json.dumps(list(Message.history.values()), default=str)
    assert "601234567" not in kept
    assert "602222222" in kept


# Safety


@pytest.mark.parametrize("name", ["phone-checks", "logout", "confirm"])
def test_changes_need_the_csrf_token(page, name):
    strict = APIClient(enforce_csrf_checks=True)
    address = (
        url("phone-check-confirm", check_id="00000000-0000-4000-8000-000000000000")
        if name == "confirm"
        else url(name)
    )

    assert strict.post(address).status_code == 403
    # The page reads "me" first, which gives it the token.
    token = strict.get(url("me")).cookies["csrftoken"].value
    assert strict.post(address, HTTP_X_CSRFTOKEN=token).status_code != 403


def test_a_switched_off_page_sends_no_codes(browser, page, sent):
    page.online.is_enabled = False
    page.online.save()

    assert ask(browser).status_code == 404
    assert not sent


def test_old_checks_are_deleted_and_the_log_forgets_the_numbers(browser, page):
    prove(browser, remember=False)
    old = timezone.now() - dt.timedelta(days=31)
    PhoneCheck.objects.update(created_at=old)
    Message.objects.update(created_at=old)
    RememberedPhone.objects.update(expires_at=timezone.now())
    ask(browser, "602222222")

    assert delete_old_phone_checks() == 1

    assert [check.phone for check in PhoneCheck.objects.all()] == ["+48602222222"]
    assert not RememberedPhone.objects.exists()
    assert sorted(Message.objects.values_list("recipient", flat=True)) == ["", "+48602222222"]
    assert "601234567" not in json.dumps(list(Message.history.values()), default=str)


# The log of the salon


def test_the_log_shows_a_code_with_its_number_and_cannot_send_it_again(
    browser, page, api_client_for, sent
):
    ask(browser)
    owner = api_client_for(page.tenant)
    log = reverse("message-list")

    row = owner.get(log).json()["results"][0]

    assert (row["kind"], row["client"], row["recipient"]) == ("phone_code", None, PHONE)
    assert len(owner.get(log, {"search": "601 234"}).json()["results"]) == 1
    assert owner.get(log, {"search": "602"}).json()["results"] == []
    assert owner.get(log, {"search": "Zofia"}).json()["results"] == []
    Message.objects.update(status=MessageStatus.FAILED)
    assert owner.post(reverse("message-resend", args=[row["id"]])).status_code == 400
    assert len(sent) == 1


# Cloudflare Turnstile


@pytest.fixture
def cloudflare(monkeypatch):
    """The real check with a given answer of Cloudflare."""
    monkeypatch.undo()

    def check(answer, token="token"):
        asked = []

        def handler(request: httpx.Request) -> httpx.Response:
            asked.append(request.content.decode())
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(200, json=answer)

        return turnstile.is_person(token, "10.0.0.1", httpx.MockTransport(handler)), asked

    return check


def test_cloudflare_decides_who_is_a_person(cloudflare, settings):
    settings.TURNSTILE_SECRET_KEY = "secret"

    passed, asked = cloudflare({"success": True})
    assert passed
    assert asked == ["secret=secret&response=token&remoteip=10.0.0.1"]
    assert cloudflare({"success": False})[0] is False
    assert cloudflare(["odd"])[0] is False
    assert cloudflare(httpx.ConnectTimeout("late"))[0] is False


def test_nobody_passes_without_a_token_or_the_secret(cloudflare, settings):
    assert cloudflare({"success": True}, token="") == (False, [])
    settings.TURNSTILE_SECRET_KEY = ""
    assert cloudflare({"success": True}) == (False, [])
