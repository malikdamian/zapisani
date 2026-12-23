"""What a client had and paid last time (UX-4), and saving a visit at that price."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from bookings.models import BookingItem, BookingStatus
from core.models import Role
from core.tests.helpers import BOOKING_STAFF
from sales.tests.conftest import at, visit

pytestmark = pytest.mark.django_db

OCTOBER = dt.date(2026, 10, 5)
NOVEMBER = dt.date(2026, 11, 2)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def last(client, person):
    return client.get(reverse("booking-last-services"), {"client": person.pk})


def close(owner, booking, total="120.00", method="card", **item):
    booking.refresh_from_db()
    services = [
        {"kind": "service", "booking_item": row.pk, "list_price": "120.00"} | item
        for row in booking.items.all()
    ]
    payments = [{"method": method, "amount": total}] if Decimal(total) else []
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": services,
        "payments": payments,
    }
    response = owner.post(reverse("sale-list"), body, format="json")
    assert response.status_code == 201, response.json()
    return response.json()


def test_the_latest_price_before_discounts_and_the_length(owner, salon):
    close(owner, visit(salon, start=at(10, date=OCTOBER)))
    booking = visit(salon, person=salon.ola, start=at(10, date=NOVEMBER))
    booking.items.update(ends_at=at(11, 15, date=NOVEMBER), duration_minutes=75)
    close(owner, booking, "180.00", list_price="200.00", discount="20.00")

    assert last(owner, salon.zofia).json() == [
        {
            "service": salon.manicure.pk,
            "staff_member": salon.ola.pk,
            "starts_at": "2026-11-02T10:00:00+01:00",
            "duration_minutes": 75,
            "price": "200.00",
        }
    ]


def test_a_free_service_and_a_voided_checkout_do_not_count(owner, salon):
    close(owner, visit(salon, start=at(10, date=OCTOBER)), "150.00", list_price="150.00")
    close(owner, visit(salon, start=at(10, date=NOVEMBER)), "0", is_free=True)
    wrong = close(owner, visit(salon, start=at(14, date=NOVEMBER)), "999.00", list_price="999.00")
    owner.post(reverse("sale-void", args=[wrong["id"]]), {"reason": "Pomyłka"})

    assert [row["price"] for row in last(owner, salon.zofia).json()] == ["150.00"]


def test_visits_from_before_checkout_count_unless_they_have_a_range(owner, salon):
    done = BookingStatus.COMPLETED
    visit(salon, start=at(10, date=OCTOBER), status=done, price="130")
    visit(salon, start=at(10, date=NOVEMBER), status=done, price="150", price_max="250")
    visit(salon, start=at(12, date=NOVEMBER), status=BookingStatus.NO_SHOW, price="500")

    assert [row["price"] for row in last(owner, salon.zofia).json()] == ["130.00"]


def test_a_client_without_visits_another_salon_and_permissions(
    owner, api_client_for, tenant_a, tenant_b, salon
):
    close(owner, visit(salon, start=at(10, date=OCTOBER)))

    assert last(owner, salon.iwona).json() == []
    assert last(api_client_for(tenant_b), salon.zofia).status_code == 400
    books = api_client_for(tenant_a, role=Role.STAFF, permissions=BOOKING_STAFF)
    assert last(books, salon.zofia).status_code == 200
    assert last(api_client_for(tenant_a, role=Role.STAFF), salon.zofia).status_code == 403
    assert last(api_client_for(None), salon.zofia).status_code == 403
    assert last(APIClient(), salon.zofia).status_code in (401, 403)


def test_a_visit_is_booked_and_changed_at_a_typed_price(owner, salon):
    salon.manicure.price_max = Decimal(250)
    salon.manicure.save()
    item = {
        "service": salon.manicure.pk,
        "staff_member": salon.ania.pk,
        "starts_at": at(10).isoformat(),
    }

    made = owner.post(
        reverse("booking-list"),
        {"client": salon.zofia.pk, "items": [item | {"price": "200.00"}]},
        format="json",
    ).json()
    row = BookingItem.objects.get(booking=made["id"])
    assert (row.price, row.price_max) == (Decimal(200), None)

    def change(version, **fields):
        body = {"version": version, "items": [item | fields]}
        response = owner.patch(reverse("booking-detail", args=[made["id"]]), body, format="json")
        assert response.status_code == 200, response.json()
        row.refresh_from_db()
        return row.price

    # Without a price the visit keeps its own.
    assert change(made["version"], starts_at=at(11).isoformat()) == Decimal(200)
    assert change(made["version"] + 1, price="220.00") == Decimal(220)
    negative = {"client": salon.iwona.pk, "items": [item | {"price": "-1"}]}
    assert owner.post(reverse("booking-list"), negative, format="json").status_code == 400
