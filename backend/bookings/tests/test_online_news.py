""" "Nowe z internetu" (ONL-11): what clients booked or cancelled and nobody has opened."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking, BookingStatus
from bookings.online import book_online, cancel_online
from bookings.rules import ItemRequest
from bookings.visits import VisitData, create_visit
from core.models import Perm, Role

from .conftest import at

pytestmark = pytest.mark.django_db

NEWS = reverse("booking-online-news")
SEEN = reverse("booking-online-news-seen")


def visit(salon, hour=10, client=None) -> VisitData:
    item = ItemRequest(salon.manicure, salon.ania, at(hour))
    return VisitData(client or salon.zofia, [item])


def ids(client) -> list[int]:
    return [booking["id"] for booking in client.get(NEWS).json()]


def mark(client, *bookings):
    data = {"bookings": [{"id": one.pk, "version": one.version} for one in bookings]}
    return client.post(SEEN, data, format="json")


def test_an_online_visit_is_news_until_somebody_opens_it(salon, api_client_for):
    reception = api_client_for(salon.tenant, role=Role.RECEPTION)
    owner = api_client_for(salon.tenant)
    create_visit(owner.user.memberships.get(), visit(salon, 12))
    first, second = (
        book_online(salon.tenant, visit(salon)),
        book_online(salon.tenant, visit(salon, 11, salon.iwona)),
    )

    assert ids(reception) == ids(owner) == [second.pk, first.pk]
    before = timezone.now()
    assert mark(reception, first).status_code == 204
    assert ids(owner) == [second.pk]

    # The other calendars learn it from the changes they ask for.
    changes = owner.get(reverse("booking-calendar"), {"changed_since": before.isoformat()}).json()
    assert [(one["id"], one["is_online_news"], one["version"]) for one in changes] == [
        (first.pk, False, first.version)
    ]
    history = owner.get(reverse("booking-history", args=[first.pk])).json()
    assert len(history) == 1


def test_a_visit_cancelled_online_is_news_again(salon, api_client_for):
    owner = api_client_for(salon.tenant)
    booking = book_online(salon.tenant, visit(salon))
    mark(owner, booking)
    assert ids(owner) == []

    cancelled = cancel_online(booking)

    [news] = owner.get(NEWS).json()
    assert (news["id"], news["status"], news["source"]) == (
        booking.pk,
        "cancelled_client",
        "online",
    )
    # "Oznacz wszystkie" of somebody who has not seen the cancellation yet.
    mark(owner, booking)
    assert ids(owner) == [booking.pk]
    mark(owner, cancelled)
    assert ids(owner) == []
    # A second click on the link in the SMS changes nothing.
    cancel_online(cancelled)
    assert ids(owner) == []


@pytest.mark.parametrize(
    ("status", "listed"),
    [
        (BookingStatus.SCHEDULED, True),
        (BookingStatus.CONFIRMED, True),
        (BookingStatus.CANCELLED_CLIENT, True),
        (BookingStatus.CANCELLED_SALON, False),
        (BookingStatus.COMPLETED, False),
        (BookingStatus.NO_SHOW, False),
        (BookingStatus.DELETED, False),
    ],
)
def test_a_visit_the_salon_has_dealt_with_is_no_news(salon, api_client_for, status, listed):
    booking = book_online(salon.tenant, visit(salon))
    Booking.objects.filter(pk=booking.pk).update(status=status)

    assert (ids(api_client_for(salon.tenant)) == [booking.pk]) is listed


@pytest.mark.parametrize(
    ("permissions", "status"),
    [
        ([], 403),
        ([Perm.MANAGE_OWN_BOOKINGS], 403),
        ([Perm.VIEW_ALL_BOOKINGS], 200),
        ([Perm.MANAGE_ALL_BOOKINGS], 200),
    ],
)
def test_the_list_is_for_whoever_sees_everyones_visits(salon, api_client_for, permissions, status):
    booking = book_online(salon.tenant, visit(salon))
    client = api_client_for(salon.tenant, role=Role.STAFF, permissions=permissions)

    assert client.get(NEWS).status_code == status
    assert mark(client, booking).status_code == (204 if status == 200 else 403)
    assert Booking.objects.get().is_online_news is (status == 403)


def test_another_salon_sees_and_marks_nothing(salon, api_client_for, tenant_b):
    booking = book_online(salon.tenant, visit(salon))
    stranger = api_client_for(tenant_b)

    assert ids(stranger) == []
    assert mark(stranger, booking).status_code == 204
    assert Booking.objects.get().is_online_news is True


def test_seen_needs_visits(salon, api_client_for):
    assert mark(api_client_for(salon.tenant)).status_code == 400


def test_staff_without_details_get_no_news_mark(salon, api_client_for, make_member):
    book_online(salon.tenant, visit(salon))
    client = api_client_for(salon.tenant, role=Role.STAFF, permissions=[])
    salon.ania.membership = client.user.memberships.get()
    salon.ania.save()

    since = (timezone.now() - dt.timedelta(minutes=1)).isoformat()
    [seen] = client.get(reverse("booking-calendar"), {"changed_since": since}).json()
    assert seen["is_online_news"] is False
