"""The last and next visit of a client (#132): from Zapisani's visits and Beautymanago; and
the number of her visits (FIX-2)."""

import datetime as dt

import pytest
from django.urls import reverse

from bookings.models import BookingStatus
from clients.models import Client
from sales.tests.conftest import at, visit

pytestmark = pytest.mark.django_db

NOV_2 = dt.date(2026, 11, 2)


def dates(client, person):
    data = client.get(reverse("client-detail", args=[person.pk])).json()
    return data["last_visit_at"], data["next_visit_at"]


def test_the_last_visit_is_the_latest_completed_one(owner, salon):
    visit(salon, start=at(10, date=NOV_2), status=BookingStatus.COMPLETED)
    visit(salon, start=at(10, date=dt.date(2026, 10, 1)), status=BookingStatus.COMPLETED)
    visit(salon, start=at(10, date=dt.date(2026, 11, 20)), status=BookingStatus.CANCELLED_CLIENT)
    visit(salon, start=at(10, date=dt.date(2026, 11, 25)), status=BookingStatus.NO_SHOW)

    assert dates(owner, salon.zofia) == ("2026-11-02T10:00:00+01:00", None)


@pytest.mark.parametrize(
    ("legacy", "expected"),
    [
        (dt.datetime(2026, 12, 1, 9, tzinfo=dt.UTC), "2026-12-01T10:00:00+01:00"),
        (dt.datetime(2026, 1, 5, 9, tzinfo=dt.UTC), "2026-11-02T10:00:00+01:00"),
    ],
    ids=["beautymanago-later", "zapisani-later"],
)
def test_the_beautymanago_date_counts_when_it_is_later(owner, salon, legacy, expected):
    Client.objects.filter(pk=salon.zofia.pk).update(legacy_last_visit_at=legacy)
    visit(salon, start=at(10, date=NOV_2), status=BookingStatus.COMPLETED)

    assert dates(owner, salon.zofia)[0] == expected


def test_the_next_visit_is_the_earliest_open_one_from_now(owner, salon):
    visit(salon, start=at(9, date=NOV_2), status=BookingStatus.SCHEDULED)
    visit(salon, start=at(10, date=dt.date(2030, 1, 10)), status=BookingStatus.SCHEDULED)
    visit(salon, start=at(10, date=dt.date(2030, 1, 5)), status=BookingStatus.CONFIRMED)
    visit(salon, start=at(10, date=dt.date(2030, 1, 2)), status=BookingStatus.CANCELLED_CLIENT)

    assert dates(owner, salon.zofia) == (None, "2030-01-05T10:00:00+01:00")


def test_clients_without_visits_sort_last_both_ways(owner, salon):
    visit(salon, start=at(10, date=NOV_2), status=BookingStatus.COMPLETED)
    visit(salon, client=salon.iwona, start=at(12, date=NOV_2), status=BookingStatus.COMPLETED)
    Client.objects.create(tenant=salon.tenant, first_name="Bez", last_name="Wizyt")

    def order(ordering):
        rows = owner.get(reverse("client-list"), {"ordering": ordering}).json()["results"]
        return [row["last_name"] for row in rows]

    assert order("-last_visit_at")[-1] == "Wizyt"
    assert order("last_visit_at")[-1] == "Wizyt"
    assert order("-last_visit_at")[0] == salon.iwona.last_name


def test_the_visit_count_is_her_completed_visits(owner, salon):
    visit(salon, start=at(10, date=NOV_2), status=BookingStatus.COMPLETED)
    visit(salon, start=at(10, date=dt.date(2026, 10, 1)), status=BookingStatus.COMPLETED)
    visit(salon, start=at(10, date=dt.date(2026, 11, 20)), status=BookingStatus.CANCELLED_CLIENT)
    visit(salon, start=at(10, date=dt.date(2030, 1, 5)), status=BookingStatus.SCHEDULED)
    visit(salon, client=salon.iwona, start=at(12, date=NOV_2), status=BookingStatus.COMPLETED)
    Client.objects.create(tenant=salon.tenant, first_name="Bez", last_name="Wizyt")

    rows = owner.get(reverse("client-list"), {"search": ""}).json()["results"]
    counts = {row["last_name"]: row["visit_count"] for row in rows}

    assert counts == {salon.zofia.last_name: 2, salon.iwona.last_name: 1, "Wizyt": 0}
    detail = owner.get(reverse("client-detail", args=[salon.zofia.pk])).json()
    assert detail["visit_count"] == 2
