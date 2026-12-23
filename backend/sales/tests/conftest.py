import datetime as dt
from decimal import Decimal

import pytest

from bookings.models import Booking, BookingItem, BookingStatus
from bookings.tests.conftest import MONDAY, WARSAW, Salon, at, salon  # noqa: F401
from core.models import Membership, Role
from core.tests.helpers import BOOKING_STAFF

PAST_MONDAY = dt.date(2026, 11, 2)


def visit(
    shop: Salon,
    person=None,
    start: dt.datetime | None = None,
    status: str = BookingStatus.CONFIRMED,
    price: str = "120",
    price_max: str | None = None,
    service=None,
    client=None,
) -> Booking:
    start = start or at(10)
    booking = Booking.objects.create(tenant=shop.tenant, client=client or shop.zofia, status=status)
    BookingItem.objects.create(
        tenant=shop.tenant,
        booking=booking,
        service=service or shop.manicure,
        staff_member=person or shop.ania,
        starts_at=start,
        ends_at=start + dt.timedelta(hours=1),
        duration_minutes=60,
        price=Decimal(price),
        price_max=Decimal(price_max) if price_max else None,
        is_active=booking.is_active,
    )
    return booking


def add_item(shop: Salon, booking: Booking, service, person, start, price: str) -> BookingItem:
    return BookingItem.objects.create(
        tenant=shop.tenant,
        booking=booking,
        position=booking.items.count(),
        service=service,
        staff_member=person,
        starts_at=start,
        ends_at=start + dt.timedelta(hours=1),
        duration_minutes=60,
        price=Decimal(price),
        is_active=booking.is_active,
    )


def link(client, person) -> None:
    """Makes ``person`` the staff member of the client's account."""
    person.membership = Membership.objects.get(user=client.user)
    person.save()


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def staff_ania(api_client_for, tenant_a, salon):  # noqa: F811
    """Ania books and checks out her own visits."""
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=BOOKING_STAFF)
    link(client, salon.ania)
    return client


@pytest.fixture
def reception(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.RECEPTION)


__all__ = ["MONDAY", "WARSAW", "at"]
