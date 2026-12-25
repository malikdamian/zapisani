"""Add-ons in visits (ADD-2, ADR 015)."""

# The messages use the en dash of time ranges, as the calendar shows them.
# ruff: noqa: RUF001
from decimal import Decimal

import pytest
from django.urls import reverse

from bookings.models import Booking, BookingItemAddOn, BookingStatus
from core.models import Role
from core.tests.helpers import BOOKING_STAFF
from sales.tests.conftest import link, visit
from services.models import AddOn, Service, ServiceCategory
from staff.models import StaffService

from .conftest import at

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def lamp(salon) -> AddOn:
    return make_add_on(salon.manicure, "Lampa LED", "50", 10)


@pytest.fixture
def pattern(salon) -> AddOn:
    return make_add_on(salon.manicure, "Zdobienie", "20", 15)


def make_add_on(service, name, price, minutes) -> AddOn:
    add_on = AddOn.objects.create(
        tenant=service.tenant, name=name, price=Decimal(price), extra_minutes=minutes
    )
    add_on.services.add(service)
    return add_on


def item(salon, *add_ons, service=None, person=None, start=None, **fields):
    """One service of a visit; an add-on is an ``AddOn`` or a (AddOn, fields) pair."""
    pairs = [pair if isinstance(pair, tuple) else (pair, {}) for pair in add_ons]
    return {
        "service": (service or salon.manicure).pk,
        "staff_member": (person or salon.ania).pk,
        "starts_at": (start or at(10)).isoformat(),
        "add_ons": [{"add_on": add_on.pk} | extra for add_on, extra in pairs],
    } | fields


def post(client, salon, *items):
    body = {"client": salon.zofia.pk, "items": list(items)}
    return client.post(reverse("booking-list"), body, format="json")


def book(client, salon, *items):
    response = post(client, salon, *items)
    assert response.status_code == 201, response.json()
    return response.json()


def patch(client, booking, *items):
    body = {"version": booking["version"], "items": list(items)}
    return client.patch(reverse("booking-detail", args=[booking["id"]]), body, format="json")


def change(client, booking, *items):
    response = patch(client, booking, *items)
    assert response.status_code == 200, response.json()
    return response.json()


def rows(booking, index=0) -> list[tuple[str, str, int]]:
    return [
        (row["name"], row["price"], row["extra_minutes"])
        for row in booking["items"][index]["add_ons"]
    ]


# --- Length ------------------------------------------------------------------------------------


def test_add_ons_make_the_service_longer(owner, salon, lamp, pattern):
    booking = book(owner, salon, item(salon, lamp, pattern))

    service = booking["items"][0]
    assert (service["duration_minutes"], service["price"]) == (85, "120.00")
    assert rows(booking) == [("Lampa LED", "50.00", 10), ("Zdobienie", "20.00", 15)]


def test_an_add_on_without_its_time(owner, salon, lamp):
    booking = book(owner, salon, item(salon, (lamp, {"without_time": True})))
    assert booking["items"][0]["duration_minutes"] == 60
    assert rows(booking) == [("Lampa LED", "50.00", 0)]

    longer = change(owner, booking, item(salon, (lamp, {"without_time": False})))
    assert longer["items"][0]["duration_minutes"] == 70
    assert rows(longer) == [("Lampa LED", "50.00", 10)]


def test_a_typed_length_is_the_length_with_add_ons(owner, salon, lamp):
    booking = book(owner, salon, item(salon, lamp, duration_minutes=60))

    assert booking["items"][0]["duration_minutes"] == 60
    assert rows(booking) == [("Lampa LED", "50.00", 10)]


def test_a_service_without_a_length_still_needs_one(owner, salon):
    talk = make_add_on(salon.consultation, "Zdjęcia", "0", 10)

    response = post(owner, salon, item(salon, talk, service=salon.consultation))

    assert response.json() == {"items": ["Podaj czas trwania wizyty."]}


def test_a_visit_that_does_not_fit_with_its_add_on(owner, salon, lamp):
    visit(salon, start=at(11))
    long = item(salon, lamp)

    check = owner.post(reverse("booking-check"), {"items": [long]}, format="json").json()
    assert check["conflicts"][0] == "Ania Kowal ma już wizytę 11:00–12:00."
    assert check["items"][0]["duration_minutes"] == 70
    assert post(owner, salon, long).status_code == 400

    book(owner, salon, item(salon, (lamp, {"without_time": True})))


# --- What may be added -------------------------------------------------------------------------


def test_only_active_add_ons_of_the_service_once(owner, salon, lamp):
    other = make_add_on(salon.pedicure, "Peeling stóp", "30", 5)
    old = make_add_on(salon.manicure, "Stary", "30", 5)
    old.is_archived = True
    old.save()

    assert post(owner, salon, item(salon, other)).json() == {
        "items": ["Peeling stóp nie pasuje do usługi Manicure hybrydowy."]
    }
    assert post(owner, salon, item(salon, old)).json() == {"items": ["Stary jest w archiwum."]}
    assert post(owner, salon, item(salon, lamp, lamp)).json() == {
        "items": ["Lampa LED jest na liście dwa razy."]
    }


def test_a_visit_keeps_an_add_on_that_left_the_list(owner, salon, lamp, pattern):
    booking = book(owner, salon, item(salon, lamp))
    lamp.name, lamp.price, lamp.extra_minutes, lamp.is_archived = "Lampa", Decimal(80), 30, True
    lamp.save()
    lamp.services.set([salon.pedicure])

    changed = change(owner, booking, item(salon, lamp, pattern, start=at(12)))

    assert rows(changed) == [("Lampa LED", "50.00", 10), ("Zdobienie", "20.00", 15)]
    assert changed["items"][0]["duration_minutes"] == 85


def test_another_salons_add_on(owner, salon, tenant_b):
    category = ServiceCategory.objects.create(tenant=tenant_b, name="Twarz")
    service = Service.objects.create(tenant=tenant_b, category=category, name="RF")

    response = post(owner, salon, item(salon, make_add_on(service, "Szyja", "100", 10)))

    assert response.status_code == 400
    assert "add_ons" in response.json()["items"]["0"]


# --- Changing the visit ------------------------------------------------------------------------


def test_a_change_without_add_ons_keeps_them(owner, salon, lamp):
    booking = book(owner, salon, item(salon, (lamp, {"price": "45.00"})))
    moved = item(salon, start=at(13))
    del moved["add_ons"]

    changed = change(owner, booking, moved)

    assert rows(changed) == [("Lampa LED", "45.00", 10)]
    assert changed["items"][0]["duration_minutes"] == 70


def test_unticking_and_ticking_again(owner, salon, lamp, pattern):
    booking = book(owner, salon, item(salon, (lamp, {"price": "45.00"}), pattern))

    fewer = change(owner, booking, item(salon, pattern))
    assert (rows(fewer), fewer["items"][0]["duration_minutes"]) == (
        [("Zdobienie", "20.00", 15)],
        75,
    )
    # Ticked again it has the price of the list.
    assert rows(change(owner, fewer, item(salon, lamp))) == [("Lampa LED", "50.00", 10)]


def test_removing_or_replacing_a_service_removes_its_add_ons(owner, salon, lamp):
    StaffService.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, service=salon.pedicure
    )
    booking = book(
        owner,
        salon,
        item(salon, lamp),
        item(salon, service=salon.pedicure, start=at(12)),
    )

    left = change(owner, booking, item(salon, service=salon.pedicure, start=at(12)))
    assert rows(left) == []
    assert not BookingItemAddOn.objects.exists()

    replaced = change(owner, left, item(salon, lamp))
    replaced = change(owner, replaced, item(salon, service=salon.pedicure))
    assert rows(replaced) == []


def test_add_ons_stay_with_their_service_when_the_order_changes(owner, salon, lamp):
    StaffService.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, service=salon.pedicure
    )
    booking = book(
        owner, salon, item(salon, lamp), item(salon, service=salon.pedicure, start=at(12))
    )
    first, second = item(salon, service=salon.pedicure), item(salon, start=at(12))
    del second["add_ons"]

    changed = change(owner, booking, first, second)

    assert [row["service"] for row in changed["items"]] == [salon.pedicure.pk, salon.manicure.pk]
    assert (rows(changed, 0), rows(changed, 1)) == ([], [("Lampa LED", "50.00", 10)])


def test_cancelling_and_restoring_keeps_add_ons(owner, salon, lamp):
    booking = book(owner, salon, item(salon, lamp))
    url = reverse("booking-set-status", args=[booking["id"]])
    cancelled = owner.post(
        url,
        {"version": 1, "status": BookingStatus.CANCELLED_CLIENT, "cancel_reason": "client"},
        format="json",
    ).json()

    restored = owner.post(
        url, {"version": cancelled["version"], "status": BookingStatus.SCHEDULED}, format="json"
    ).json()

    assert rows(restored) == [("Lampa LED", "50.00", 10)]


# --- Prices ------------------------------------------------------------------------------------


def set_price(client, booking, **fields):
    body = {"version": booking["version"], "item": booking["items"][0]["id"], "price": "35.00"}
    url = reverse("booking-set-price", args=[booking["id"]])
    return client.patch(url, body | fields, format="json")


def test_changing_the_price_of_an_add_on(owner, salon, lamp):
    booking = book(owner, salon, item(salon, lamp))
    add_on = booking["items"][0]["add_ons"][0]["id"]

    changed = set_price(owner, booking, add_on=add_on).json()

    assert changed["items"][0]["price"] == "120.00"
    assert rows(changed) == [("Lampa LED", "35.00", 10)]
    assert set_price(owner, booking, add_on=add_on).status_code == 409
    assert set_price(owner, changed, add_on=add_on + 1).json() == {
        "add_on": ["Tego dodatku nie ma w tej wizycie."]
    }


def test_what_a_client_spent_before_checkout_existed(owner, salon, lamp):
    booking = book(owner, salon, item(salon, lamp))
    Booking.objects.filter(pk=booking["id"]).update(status=BookingStatus.COMPLETED)

    counters = owner.get(reverse("booking-summary"), {"client": salon.zofia.pk}).json()
    last = owner.get(reverse("booking-last-services"), {"client": salon.zofia.pk}).json()

    assert counters["spent"] == "170.00"
    # The hint for the next visit is about the service alone.
    assert (last[0]["price"], last[0]["duration_minutes"]) == ("120.00", 60)


# --- History and who sees what -----------------------------------------------------------------


def test_the_history_of_the_visit(owner, salon, lamp, pattern):
    booking = book(owner, salon, item(salon, lamp))
    booking = change(owner, booking, item(salon, (lamp, {"price": "40.00"}), pattern))
    change(owner, booking, item(salon, pattern))

    entries = owner.get(reverse("booking-history", args=[booking["id"]])).json()
    changes = [
        {
            (change["label"], change["old"], change["new"])
            for change in entry["changes"]
            if change["field"].startswith("add_on")
        }
        for entry in entries
    ]

    assert len({entry["id"] for entry in entries}) == len(entries)
    assert changes == [
        {("Dodatek", "Lampa LED", None)},
        {
            ("Lampa LED: cena", "50,00", "40,00"),
            ("Dodatek", None, "Zdobienie"),
            ("Zdobienie: cena", None, "20,00"),
        },
        {("Dodatek", None, "Lampa LED"), ("Lampa LED: cena", None, "50,00")},
    ]


@pytest.mark.parametrize("permissions, price", [([], None), (BOOKING_STAFF, "50.00")])
def test_staff_who_only_see_their_calendar_get_names_without_prices(
    permissions, price, owner, api_client_for, tenant_a, salon, lamp
):
    booking = book(owner, salon, item(salon, lamp))
    ania = api_client_for(tenant_a, role=Role.STAFF, permissions=permissions)
    link(ania, salon.ania)

    seen = ania.get(reverse("booking-detail", args=[booking["id"]])).json()

    assert [
        (row["name"], row["price"], row["extra_minutes"]) for row in seen["items"][0]["add_ons"]
    ] == [("Lampa LED", price, 10)]


def test_more_add_ons_need_no_more_queries(owner, salon, lamp, django_assert_max_num_queries):
    day = {"start": "2027-03-15", "end": "2027-03-15"}
    book(owner, salon, item(salon, lamp))
    with django_assert_max_num_queries(100) as few:
        owner.get(reverse("booking-calendar"), day)
        queries = len(few)
    book(owner, salon, item(salon, lamp, person=salon.ola))
    book(owner, salon, item(salon, lamp, start=at(14)))

    with django_assert_max_num_queries(queries):
        assert len(owner.get(reverse("booking-calendar"), day).json()) == 3
