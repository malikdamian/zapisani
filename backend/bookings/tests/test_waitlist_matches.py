"""Who is waiting for a freed time (WL-3). MONDAY is 15 March 2027; both people work 9-17."""

import datetime as dt

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from bookings.models import WaitlistContact, WaitlistEntry
from core.models import Perm, Role
from sales.tests.conftest import visit
from scheduling.models import TimeOff, TimeOffKind, TimeOffStatus
from staff.models import StaffService

from .conftest import MONDAY, WARSAW, at

pytestmark = pytest.mark.django_db

TUESDAY = MONDAY + dt.timedelta(days=1)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture(autouse=True)
def the_week_before(monkeypatch):
    now = dt.datetime(2027, 3, 11, 12, tzinfo=WARSAW)
    monkeypatch.setattr(timezone, "now", lambda: now)
    return now


def wait(salon, client=None, people=(), **fields) -> WaitlistEntry:
    values = {
        "tenant": salon.tenant,
        "client": client or salon.zofia,
        "service": salon.manicure,
        "date_from": dt.date(2027, 3, 1),
        "date_to": dt.date(2027, 4, 1),
    }
    entry = WaitlistEntry.objects.create(**values | fields)
    entry.staff_members.set(people)
    return entry


def freed(client, person, start, end):
    params = {
        "staff_member": person.pk,
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
    }
    response = client.get(reverse("waitlist-matches"), params)
    assert response.status_code == 200, response.json()
    return [
        (
            row["entry"]["id"],
            dt.datetime.fromisoformat(row["starts_at"]).astimezone(WARSAW).strftime("%H:%M"),
            dt.datetime.fromisoformat(row["ends_at"]).astimezone(WARSAW).strftime("%H:%M"),
        )
        for row in response.json()
    ]


def test_only_entries_with_a_fitting_day_person_and_service_match(owner, salon):
    fits = wait(salon)
    for_ania = wait(salon, people=[salon.ania], weekdays=[0, 2])
    wait(salon, people=[salon.ola])
    wait(salon, weekdays=[1])
    wait(salon, date_from=TUESDAY)
    wait(salon, date_to=MONDAY - dt.timedelta(days=1))
    # Nobody chosen, and Ania does not do pedicures; choosing her says she may.
    wait(salon, service=salon.pedicure)
    asked = wait(salon, service=salon.pedicure, people=[salon.ania])
    wait(salon, status="closed")

    assert freed(owner, salon.ania, at(10), at(11)) == [
        (fits.pk, "10:00", "11:00"),
        (for_ania.pk, "10:00", "11:00"),
        (asked.pk, "10:00", "11:30"),
    ]


def test_the_hours_she_asked_for_bound_the_start_and_the_end(owner, salon):
    after = wait(salon, time_from=dt.time(10, 30))
    before = wait(salon, time_to=dt.time(11))
    wait(salon, time_from=dt.time(12))
    # The free half hour before the freed time makes room for her.
    early = wait(salon, time_to=dt.time(10, 30))
    wait(salon, time_to=dt.time(10))

    assert freed(owner, salon.ania, at(10), at(11)) == [
        (after.pk, "10:30", "11:30"),
        (before.pk, "10:00", "11:00"),
        (early.pk, "09:30", "10:30"),
    ]


def test_a_free_gap_next_to_the_freed_time_counts(owner, salon):
    entry = wait(salon, duration_minutes=90)
    visit(salon, start=at(9))
    visit(salon, start=at(12, 30), client=salon.iwona)

    # 10:00-11:00 was freed, and 11:00-12:30 was free anyway.
    assert freed(owner, salon.ania, at(10), at(11)) == [(entry.pk, "10:00", "11:30")]

    visit(salon, start=at(11), client=salon.iwona)
    assert freed(owner, salon.ania, at(10), at(11)) == []


def test_the_start_nearest_to_the_freed_time_is_offered(owner, salon):
    entry = wait(salon, duration_minutes=90)
    visit(salon, start=at(16), client=salon.iwona)

    # The whole day before is free: 14:30, not the first start that touches the freed hour.
    assert freed(owner, salon.ania, at(15), at(16)) == [(entry.pk, "14:30", "16:00")]


def test_blocked_past_and_absent_times_match_nobody(owner, salon, monkeypatch):
    entry = wait(salon)
    monkeypatch.setattr(timezone, "now", lambda: at(10, 20))
    assert freed(owner, salon.ania, at(10), at(11)) == [(entry.pk, "10:25", "11:25")]
    assert freed(owner, salon.ania, at(9), at(10)) == []

    TimeOff.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ania,
        kind=TimeOffKind.values[0],
        first_day=MONDAY,
        last_day=MONDAY,
        status=TimeOffStatus.APPROVED,
    )
    assert freed(owner, salon.ania, at(12), at(13)) == []


def test_the_longest_waiting_is_first_and_who_declined_this_time_is_last(owner, salon):
    first, second = wait(salon), wait(salon, client=salon.iwona)

    def decline(entry, start, person):
        owner.post(
            reverse("waitlist-contacts", args=[entry.pk]),
            {"result": "declined", "starts_at": start.isoformat(), "staff_member": person.pk},
            format="json",
        )

    decline(first, at(14), salon.ania)
    decline(first, at(10), salon.ola)
    assert [row[0] for row in freed(owner, salon.ania, at(10), at(11))] == [first.pk, second.pk]

    decline(first, at(10), salon.ania)
    params = {
        "staff_member": salon.ania.pk,
        "starts_at": at(10).isoformat(),
        "ends_at": at(11).isoformat(),
    }
    rows = owner.get(reverse("waitlist-matches"), params).json()
    assert [(row["entry"]["id"], row["declined"]) for row in rows] == [
        (second.pk, False),
        (first.pk, True),
    ]


def test_fifty_waiting_clients_cost_no_more_queries_than_one(owner, salon):
    def queries() -> int:
        with CaptureQueriesContext(connection) as captured:
            freed(owner, salon.ania, at(10), at(11))
        return len(captured)

    def add():
        entry = wait(salon, people=[salon.ania])
        WaitlistContact.objects.create(tenant=salon.tenant, entry=entry, result="thinking")

    add()
    # The first request also creates the salon's default opening hours.
    queries()
    one = queries()
    for _index in range(49):
        add()

    assert len(freed(owner, salon.ania, at(10), at(11))) == 50
    assert queries() == one


# --- Sprawdz terminy ---------------------------------------------------------------------------


def slots(client, entry):
    response = client.get(reverse("waitlist-slots", args=[entry.pk]))
    assert response.status_code == 200, response.json()
    return [
        (
            row["staff_member"],
            dt.datetime.fromisoformat(row["starts_at"]).astimezone(WARSAW).strftime("%d.%m %H:%M"),
        )
        for row in response.json()
    ]


def test_her_first_starts_are_one_per_person_and_day(owner, salon):
    for days in range(1, 4):
        salon.shift(salon.ania, date=MONDAY + dt.timedelta(days=days), start=dt.time(12))
        salon.shift(salon.ola, date=MONDAY + dt.timedelta(days=days))
    visit(salon, start=at(9))

    assert slots(owner, wait(salon)) == [
        (salon.ola.pk, "15.03 09:00"),
        (salon.ania.pk, "15.03 10:00"),
        (salon.ola.pk, "16.03 09:00"),
        (salon.ania.pk, "16.03 12:00"),
        (salon.ola.pk, "17.03 09:00"),
    ]
    picky = wait(salon, people=[salon.ania], weekdays=[1, 3], time_from=dt.time(15))
    assert slots(owner, picky) == [
        (salon.ania.pk, "16.03 15:00"),
        (salon.ania.pk, "18.03 15:00"),
    ]


def test_starts_stay_in_the_next_fourteen_days_and_her_dates(owner, salon):
    far = MONDAY + dt.timedelta(days=14)
    salon.shift(salon.ania, date=far)
    entry = wait(salon, people=[salon.ania], date_from=TUESDAY)

    assert slots(owner, entry) == []
    StaffService.objects.filter(staff_member=salon.ola).delete()
    anyone = wait(salon, date_to=MONDAY)
    assert slots(owner, anyone) == [(salon.ania.pk, "15.03 09:00")]


def test_who_may_ask_and_for_whom(api_client_for, tenant_a, tenant_b, salon):
    entry = wait(salon)
    url = reverse("waitlist-matches")
    params = {
        "staff_member": salon.ania.pk,
        "starts_at": at(10).isoformat(),
        "ends_at": at(11).isoformat(),
    }
    none = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.CASH_DESK])
    stranger = api_client_for(tenant_b)
    own = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_OWN_BOOKINGS])

    assert none.get(url, params).status_code == 403
    assert stranger.get(url, params).status_code == 400
    assert stranger.get(reverse("waitlist-slots", args=[entry.pk])).status_code == 404
    assert [row["entry"]["id"] for row in own.get(url, params).json()] == [entry.pk]
    assert own.get(url, params | {"ends_at": params["starts_at"]}).status_code == 400
