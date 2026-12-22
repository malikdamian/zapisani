"""The mark of a client's first visit on the calendar (UX-3)."""

import datetime as dt

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from bookings.models import BookingStatus
from clients.models import Client
from sales.tests.conftest import add_item, at, visit

from .conftest import MONDAY

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def first_visits(client, day=MONDAY) -> dict[int, bool]:
    response = client.get(reverse("booking-calendar"), {"start": str(day), "end": str(day)})
    assert response.status_code == 200, response.json()
    return {row["id"]: row["first_visit"] for row in response.json()}


def test_only_the_earliest_visit_is_the_first(owner, salon):
    first = visit(salon, start=at(9))
    second = visit(salon, start=at(12))
    other = visit(salon, start=at(14), client=salon.iwona)

    assert first_visits(owner) == {first.pk: True, second.pk: False, other.pk: True}
    detail = owner.get(reverse("booking-detail", args=[second.pk])).json()
    assert detail["first_visit"] is False


@pytest.mark.parametrize(
    ("status", "is_first"),
    [
        (BookingStatus.COMPLETED, False),
        (BookingStatus.CONFIRMED, False),
        (BookingStatus.CANCELLED_CLIENT, True),
        (BookingStatus.NO_SHOW, True),
    ],
)
def test_a_visit_that_did_not_happen_does_not_count(owner, salon, status, is_first):
    visit(salon, start=at(9, date=dt.date(2026, 11, 2)), status=status)
    now = visit(salon, start=at(12))

    assert first_visits(owner) == {now.pk: is_first}


def test_a_client_with_a_beautymanago_visit_is_not_new(owner, salon):
    Client.objects.filter(pk=salon.zofia.pk).update(
        legacy_last_visit_at=dt.datetime(2026, 1, 5, 9, tzinfo=dt.UTC)
    )
    booking = visit(salon)

    assert first_visits(owner) == {booking.pk: False}


def test_two_services_of_one_visit_do_not_count_as_two_visits(owner, salon):
    booking = visit(salon, start=at(9))
    add_item(salon, booking, salon.consultation, salon.ola, at(10), "0")

    assert first_visits(owner) == {booking.pk: True}


def test_the_mark_costs_no_query_per_visit(owner, salon, django_assert_max_num_queries):
    params = {"start": str(MONDAY), "end": str(MONDAY)}
    visit(salon, start=at(9))

    with CaptureQueriesContext(connection) as one:
        owner.get(reverse("booking-calendar"), params)
    for hour in (10, 11, 12):
        visit(salon, start=at(hour), client=salon.iwona)

    with django_assert_max_num_queries(len(one)):
        owner.get(reverse("booking-calendar"), params)
