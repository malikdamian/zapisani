"""The suggested day of the next visit (RET-2)."""

import datetime as dt

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from bookings.models import BookingStatus
from sales.tests.conftest import add_item, at, visit

from .conftest import MONDAY

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def interval(service, weeks):
    service.return_weeks = weeks
    service.save()


def suggested(client, booking):
    response = client.get(reverse("booking-detail", args=[booking.pk]))
    assert response.status_code == 200, response.json()
    return response.json()["suggested_return"]


def test_the_day_is_counted_from_the_visit_across_a_clock_change(owner, salon):
    # Summer time starts on 28 March 2027, between the visit and the return.
    interval(salon.manicure, 3)
    early = visit(salon, start=at(0, 30), status=BookingStatus.COMPLETED)
    late = visit(salon, start=at(23, 30), status=BookingStatus.COMPLETED)

    for booking in (early, late):
        assert suggested(owner, booking) == {"weeks": 3, "day": "2027-04-05"}


def test_the_shortest_interval_of_several_services_counts(owner, salon):
    booking = visit(salon, start=at(10))
    add_item(salon, booking, salon.pedicure, salon.ania, at(11), "150")
    add_item(salon, booking, salon.consultation, salon.ola, at(13), "0")
    assert suggested(owner, booking) is None

    interval(salon.manicure, 5)
    assert suggested(owner, booking) == {"weeks": 5, "day": "2027-04-19"}
    interval(salon.pedicure, 4)
    assert suggested(owner, booking) == {"weeks": 4, "day": "2027-04-12"}


@pytest.mark.parametrize(
    ("status", "has_day"),
    [
        (BookingStatus.SCHEDULED, True),
        (BookingStatus.CONFIRMED, True),
        (BookingStatus.COMPLETED, True),
        (BookingStatus.CANCELLED_CLIENT, False),
        (BookingStatus.CANCELLED_SALON, False),
        (BookingStatus.NO_SHOW, False),
    ],
)
def test_a_visit_that_did_not_happen_suggests_no_day(owner, salon, status, has_day):
    interval(salon.manicure, 3)

    assert (suggested(owner, visit(salon, status=status)) is not None) is has_day


def test_the_calendar_reads_the_days_without_more_queries(owner, salon):
    interval(salon.manicure, 3)

    def queries() -> int:
        with CaptureQueriesContext(connection) as captured:
            rows = owner.get(
                reverse("booking-calendar"), {"start": str(MONDAY), "end": str(MONDAY)}
            ).json()
        assert {row["suggested_return"]["day"] for row in rows} == {
            str(MONDAY + dt.timedelta(weeks=3))
        }
        return len(captured)

    visit(salon, start=at(9))
    one = queries()
    for hour in (10, 11, 12):
        visit(salon, start=at(hour))
    assert queries() == one
