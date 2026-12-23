"""What a staff member sees by default and with single flags switched on (DECISIONS.md "Roles and
permissions"): her own day, and nothing about other people's visits, clients or money."""

import datetime as dt

import pytest
from django.urls import reverse

from bookings.models import BookingStatus
from core.models import Perm, Role
from core.tests.helpers import BOOKING_STAFF
from sales.tests.conftest import link, visit

from .conftest import MONDAY, at

DAY = {"start": MONDAY, "end": MONDAY}


@pytest.fixture
def account(api_client_for, tenant_a, salon):
    """Factory: Ania's own account with the given flags (the defaults without any)."""

    def make(*permissions):
        client = api_client_for(tenant_a, role=Role.STAFF, permissions=list(permissions))
        link(client, salon.ania)
        return client

    return make


@pytest.fixture
def visits(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    return visit(salon, start=at(10)), visit(salon, person=salon.ola, start=at(12))


def detail(booking, action="detail") -> str:
    return reverse(f"booking-{action}", kwargs={"pk": booking.pk})


def ids(response) -> list[int]:
    body = response.json()
    return [row["id"] for row in (body["results"] if isinstance(body, dict) else body)]


def test_staff_get_only_their_own_visits(account, visits):
    own, olas = visits
    api = account()
    since = {"changed_since": (own.updated_at - dt.timedelta(days=1)).isoformat()}

    assert ids(api.get(reverse("booking-calendar"), DAY)) == [own.pk]
    assert ids(api.get(reverse("booking-calendar"), since)) == [own.pk]
    assert ids(api.get(reverse("booking-list"))) == [own.pk]
    assert ids(api.get(reverse("booking-list"), {"client": olas.client_id})) == [own.pk]
    assert api.get(detail(own)).status_code == 200
    assert api.get(detail(olas)).status_code == 404
    assert api.get(detail(olas, "previous-treatments")).status_code == 404


def test_staff_see_what_the_service_needs_but_no_phone_or_price(account, visits, salon):
    salon.zofia.alert = "Uczulenie na lateks"
    salon.zofia.save()
    own, _olas = visits

    for body in (
        account().get(detail(own)).json(),
        account().get(reverse("booking-calendar"), DAY).json()[0],
    ):
        assert body["client_info"]["first_name"] == "Zofia"
        assert body["client_info"]["alert"] == "Uczulenie na lateks"
        assert body["client_info"]["phone"] == ""
        assert {(item["price"], item["price_max"]) for item in body["items"]} == {(None, None)}
        assert body["sale"] is None


def test_whoever_books_sees_the_phone_and_the_price_of_her_own_visits(account, visits):
    own, olas = visits
    api = account(Perm.MANAGE_OWN_BOOKINGS)

    body = api.get(detail(own)).json()

    assert body["client_info"]["phone"] != ""
    assert body["items"][0]["price"] == "120.00"
    assert api.get(detail(olas)).status_code == 404


def test_the_previous_treatments_have_only_dates_and_services(account, salon):
    done = visit(
        salon, person=salon.ola, start=at(10, date=dt.date(2026, 1, 5)), status="completed"
    )
    visit(salon, start=at(9, date=dt.date(2026, 1, 6)), status=BookingStatus.NO_SHOW)
    later = MONDAY + dt.timedelta(days=7)
    visit(salon, start=at(10, date=later), status=BookingStatus.COMPLETED)
    own = visit(salon, start=at(10))

    rows = account().get(detail(own, "previous-treatments")).json()

    assert len(rows) == 1
    assert rows[0].keys() == {"starts_at", "services"}
    assert rows[0]["services"] == [done.items.get().service.name]


@pytest.mark.parametrize(
    "name",
    [
        "booking-quick-search",
        "booking-summary",
        "booking-last-services",
        "booking-free-slots",
        "waitlist-list",
        "client-list",
        "client-duplicates",
        "sale-list",
        "sale-to-close",
        "sale-draft",
        "voucher-list",
        "voucher-summary",
        "voucher-lookup",
        "cash-desk-day",
        "revenue-list",
        "expense-list",
        "payroll-month-for-month",
        "message-list",
        "messaging-summary",
    ],
)
def test_nothing_about_clients_sales_or_totals_is_open_to_staff(account, visits, name):
    assert account().get(reverse(name)).status_code == 403


def test_the_history_and_the_messages_of_a_visit_are_closed_to_staff(account, visits):
    own, _olas = visits
    api = account()

    assert api.get(detail(own, "history")).status_code == 403
    messages = reverse("messaging-visit", kwargs={"booking_id": own.pk})
    assert api.get(messages).status_code == 403
    of_client = reverse("messaging-client", kwargs={"client_id": own.client_id})
    assert api.get(of_client).status_code == 403


def test_staff_change_nothing(account, visits):
    own, _olas = visits
    body = {"status": "cancelled_client", "version": own.version, "cancel_reason": "client"}

    assert account().post(detail(own, "set-status"), body, format="json").status_code == 403


def test_booking_and_checkout_can_be_switched_on_for_one_person(account, visits, salon):
    past = visit(salon, start=at(10, date=dt.date(2026, 1, 5)))
    api = account(*BOOKING_STAFF)

    assert ids(api.get(reverse("sale-to-close"))) == [past.pk]
    assert api.get(reverse("sale-draft"), {"booking": past.pk}).status_code == 200
    assert api.get(reverse("cash-desk-day")).status_code == 403
    front_desk = {"items": [{"kind": "voucher", "list_price": "100.00"}], "payments": []}
    response = api.post(reverse("sale-list"), front_desk, format="json")
    assert response.status_code == 403, response.json()


@pytest.mark.parametrize("role", [Role.OWNER, Role.RECEPTION])
def test_the_owner_and_reception_see_everyone(api_client_for, tenant_a, visits, role):
    own, olas = visits
    api = api_client_for(tenant_a, role=role)

    assert ids(api.get(reverse("booking-calendar"), DAY)) == [own.pk, olas.pk]
    assert api.get(detail(olas)).json()["client_info"]["phone"] != ""
