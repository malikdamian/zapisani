"""Changing the price of a visit service (FIX-3): who may, the version, and checkout after it."""

from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from bookings.models import BookingItem, BookingStatus
from core.models import Role
from core.tests.helpers import BOOKING_STAFF
from sales.tests.conftest import PAST_MONDAY, at, link, visit

pytestmark = pytest.mark.django_db


def set_price(client, booking, price="200.00", item=None, version=None):
    booking.refresh_from_db()
    body = {
        "version": booking.version if version is None else version,
        "item": item or booking.items.get().pk,
        "price": price,
    }
    return client.patch(reverse("booking-set-price", args=[booking.pk]), body, format="json")


def test_the_price_replaces_the_copied_price_and_range(api_client_for, tenant_a, salon):
    owner = api_client_for(tenant_a)
    booking = visit(salon, price="150", price_max="250")

    response = set_price(owner, booking)

    assert response.status_code == 200, response.json()
    item = BookingItem.objects.get(booking=booking)
    assert (item.price, item.price_max) == (Decimal(200), None)
    assert response.json()["version"] == booking.version + 1
    assert item.history.first().price == Decimal(200)
    draft = owner.get(reverse("sale-draft"), {"booking": booking.pk}).json()
    assert (draft["items"][0]["price"], draft["items"][0]["catalog_price"]) == (
        "200.00",
        "120.00",
    )


def test_staff_change_the_price_of_their_own_visits_also_after_the_start(
    api_client_for, tenant_a, salon
):
    ania = api_client_for(tenant_a, role=Role.STAFF, permissions=BOOKING_STAFF)
    link(ania, salon.ania)
    past = visit(salon, start=at(10, date=PAST_MONDAY))
    olas = visit(salon, person=salon.ola)

    assert set_price(ania, past).status_code == 200
    assert set_price(ania, olas).status_code == 404


def test_a_closed_visit_another_service_and_an_old_version_are_refused(
    api_client_for, tenant_a, salon
):
    owner = api_client_for(tenant_a)
    done = visit(salon, start=at(12), status=BookingStatus.COMPLETED)
    booking = visit(salon)
    other = visit(salon, person=salon.ola)

    assert set_price(owner, done).status_code == 400
    assert set_price(owner, booking, item=other.items.get().pk).status_code == 400
    assert set_price(owner, booking, price="-1.00").status_code == 400
    conflict = set_price(owner, booking, version=booking.version - 1)
    assert conflict.status_code == 409
    assert conflict.json()["id"] == booking.pk


def test_permissions_and_another_salon(api_client_for, tenant_a, tenant_b, salon):
    booking = visit(salon)

    assert set_price(api_client_for(tenant_a, role=Role.RECEPTION), booking).status_code == 200
    no_flags = api_client_for(tenant_a, role=Role.STAFF, permissions=[])
    assert set_price(no_flags, booking).status_code == 403
    assert set_price(api_client_for(tenant_b), booking).status_code == 404
    assert set_price(APIClient(), booking).status_code in (401, 403)
