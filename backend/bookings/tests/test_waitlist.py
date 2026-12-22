"""The waitlist (WL-1): entries, contacts, booking from the list and who may use it."""

import datetime as dt
import threading
from typing import Any, cast

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from bookings.models import Booking, WaitlistContact, WaitlistEntry, WaitlistStatus
from bookings.rules import ItemRequest
from bookings.visits import VisitData, create_visit
from core.models import Membership, Perm, Role
from finance.recurring import tenant_today
from scheduling.opening import opening_hours

from .conftest import WARSAW, at

pytestmark = pytest.mark.django_db

LIST = reverse("waitlist-list")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def url(name, entry) -> str:
    return reverse(f"waitlist-{name}", args=[entry.pk])


def add(client, salon, **fields):
    data = {"client": salon.zofia.pk, "service": salon.manicure.pk} | fields
    return client.post(LIST, data, format="json")


def make(salon, client=None, people=(), **fields) -> WaitlistEntry:
    today = tenant_today(salon.tenant)
    values: dict[str, Any] = {
        "tenant": salon.tenant,
        "client": client or salon.zofia,
        "service": salon.manicure,
        "date_from": today,
        "date_to": today + dt.timedelta(days=28),
    }
    entry = WaitlistEntry.objects.create(**values | fields)
    entry.staff_members.set(people)
    return entry


def listed(api, **query) -> list[int]:
    response = api.get(LIST, query)
    assert response.status_code == 200, response.json()
    return [row["id"] for row in response.json()]


def book(client, salon, entry, person=None, start=None, **fields):
    data = {
        "client": salon.zofia.pk,
        "items": [
            {
                "service": salon.manicure.pk,
                "staff_member": (person or salon.ania).pk,
                "starts_at": (start or at(10)).isoformat(),
            }
        ],
        "waitlist_entry": entry.pk,
    }
    return client.post(reverse("booking-list"), data | fields, format="json")


# --- Entries -----------------------------------------------------------------------------------


def test_an_entry_waits_four_weeks_for_anyone_by_default(owner, salon):
    response = add(owner, salon)

    assert response.status_code == 201, response.json()
    body = response.json()
    today = tenant_today(salon.tenant)
    assert body | {"id": 0, "created_at": "", "client_info": None} == {
        "id": 0,
        "client": salon.zofia.pk,
        "client_info": None,
        "service": salon.manicure.pk,
        "duration_minutes": None,
        "staff_members": [],
        "date_from": str(today),
        "date_to": str(today + dt.timedelta(days=28)),
        "weekdays": [],
        "time_from": None,
        "time_to": None,
        "note": "",
        "status": "waiting",
        "is_expired": False,
        "booking": None,
        "last_contact": None,
        "created_by_name": body["created_by_name"],
        "created_at": "",
    }
    assert body["client_info"]["last_name"] == "Lis"
    assert WaitlistEntry.objects.get().created_by == owner.user


def test_an_entry_is_changed_and_the_change_is_in_its_history(owner, salon):
    entry = make(salon)

    changed = owner.patch(
        url("detail", entry),
        {
            "weekdays": [4, 0, 4],
            "time_from": "15:00",
            "staff_members": [salon.ania.pk],
            "duration_minutes": 90,
        },
        format="json",
    )

    assert changed.status_code == 200, changed.json()
    body = changed.json()
    assert (body["weekdays"], body["time_from"], body["staff_members"]) == (
        [0, 4],
        "15:00:00",
        [salon.ania.pk],
    )
    assert [row["action"] for row in owner.get(url("history", entry)).json()] == [
        "changed",
        "created",
    ]


@pytest.mark.parametrize(
    ("fields", "wrong"),
    [
        ({"date_from": "2027-03-10", "date_to": "2027-03-09"}, "date_to"),
        ({"time_from": "15:00", "time_to": "15:00"}, "time_to"),
        ({"weekdays": [7]}, "weekdays"),
        ({"duration_minutes": 62}, "duration_minutes"),
        ({"note": "x" * 501}, "note"),
        ({"service": None}, "service"),
    ],
)
def test_wrong_values_are_refused(owner, salon, fields, wrong):
    response = add(owner, salon, **fields)

    assert response.status_code == 400
    assert list(response.json()) == [wrong]


def test_the_database_keeps_the_dates_the_hours_and_the_booking_right(salon):
    booking = Booking.objects.create(tenant=salon.tenant, client=salon.zofia)
    today = tenant_today(salon.tenant)
    for fields in (
        {"date_to": today - dt.timedelta(days=1)},
        {"time_from": dt.time(15), "time_to": dt.time(14)},
        {"status": WaitlistStatus.BOOKED},
        {"booking": booking},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            make(salon, **fields)


# --- The list ----------------------------------------------------------------------------------


def test_the_longest_waiting_is_first_and_filters_narrow_the_list(owner, salon):
    anyone = make(salon)
    for_ania = make(salon, client=salon.iwona, people=[salon.ania, salon.ola])
    pedicure = make(salon, service=salon.pedicure, people=[salon.ola])
    WaitlistEntry.objects.filter(pk=pedicure.pk).update(
        created_at=timezone.now() - dt.timedelta(days=9)
    )
    closed = make(salon, status=WaitlistStatus.CLOSED)

    assert listed(owner) == [pedicure.pk, anyone.pk, for_ania.pk]
    assert listed(owner, service=salon.pedicure.pk) == [pedicure.pk]
    # A person's filter also shows the clients who wait for anyone.
    assert listed(owner, staff_member=salon.ania.pk) == [anyone.pk, for_ania.pk]
    assert listed(owner, client=salon.iwona.pk) == [for_ania.pk]
    assert listed(owner, search="wron") == [for_ania.pk]
    assert owner.get(url("detail", closed)).json()["status"] == "closed"


def test_an_entry_expires_at_midnight_in_the_salon(owner, salon, monkeypatch):
    entry = make(salon, date_from=dt.date(2026, 6, 1), date_to=dt.date(2026, 6, 10))

    def state_at(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)
        row = owner.get(url("detail", entry)).json()
        return row["is_expired"], listed(owner, state="waiting"), listed(owner, state="expired")

    # 23:59 on 10 June in Warsaw, then two minutes later; in UTC both are still 10 June.
    last_minute = dt.datetime(2026, 6, 10, 23, 59, tzinfo=WARSAW)
    assert state_at(last_minute) == (False, [entry.pk], [])
    assert state_at(last_minute + dt.timedelta(minutes=2)) == (True, [], [entry.pk])

    prolonged = owner.patch(url("detail", entry), {"date_to": "2026-07-08"}, format="json")
    assert prolonged.json()["is_expired"] is False


def test_the_list_costs_no_query_per_entry(owner, salon, django_assert_num_queries):

    def fill():
        entry = make(salon, people=[salon.ania])
        WaitlistContact.objects.create(
            tenant=salon.tenant, entry=entry, result="thinking", created_by=owner.user
        )

    fill()
    with CaptureQueriesContext(connection) as one:
        owner.get(LIST)
    for _index in range(5):
        fill()

    with django_assert_num_queries(len(one)):
        owner.get(LIST)


# --- Contacts and closing ----------------------------------------------------------------------


def test_the_last_contact_shows_on_the_entry(owner, salon):
    entry = make(salon)
    owner.post(url("contacts", entry), {"result": "no_answer"}, format="json")

    response = owner.post(
        url("contacts", entry),
        {
            "result": "declined",
            "starts_at": at(15).isoformat(),
            "staff_member": salon.ania.pk,
        },
        format="json",
    )

    assert response.status_code == 201, response.json()
    last = response.json()["last_contact"]
    assert (last["result"], last["staff_member"], last["message"]) == (
        "declined",
        salon.ania.pk,
        None,
    )
    assert WaitlistContact.objects.filter(entry=entry, created_by=owner.user).count() == 2
    assert owner.post(url("contacts", entry), {"result": "x"}, format="json").status_code == 400


def test_an_entry_off_the_list_cannot_be_changed(owner, salon):
    entry = make(salon)

    assert owner.post(url("close", entry)).json()["status"] == "closed"
    assert listed(owner) == []
    for response in (
        owner.post(url("close", entry)),
        owner.patch(url("detail", entry), {"note": "x"}, format="json"),
        owner.post(url("contacts", entry), {"result": "thinking"}, format="json"),
    ):
        assert (response.status_code, response.json()) == (
            400,
            {"status": ["Tej klientki nie ma już na liście oczekujących."]},
        )


def test_many_entries_leave_the_list_together_or_not_at_all(owner, salon, tenant_b):
    first, second = make(salon), make(salon, client=salon.iwona)
    closed = make(salon, status=WaitlistStatus.CLOSED)

    def bulk(*ids):
        return owner.post(reverse("waitlist-bulk-close"), {"ids": ids}, format="json")

    assert bulk(first.pk, closed.pk).status_code == 400
    assert listed(owner) == [first.pk, second.pk]
    assert bulk(first.pk, second.pk).status_code == 204
    assert listed(owner) == []


# --- Booking from the list ---------------------------------------------------------------------


def test_booking_from_the_list_takes_the_client_off_it(owner, salon):
    entry = make(salon)

    response = book(owner, salon, entry)

    assert response.status_code == 201, response.json()
    entry.refresh_from_db()
    assert (entry.status, entry.booking_id) == (WaitlistStatus.BOOKED, response.json()["id"])
    assert listed(owner) == []

    again = book(owner, salon, entry, start=at(14))
    assert again.json() == {"waitlist_entry": ["Tej klientki nie ma już na liście oczekujących."]}
    assert Booking.objects.count() == 1


def test_an_entry_of_another_client_and_a_refused_visit_change_nothing(owner, salon):
    entry = make(salon, client=salon.iwona)
    other = book(owner, salon, entry)
    assert other.json() == {"waitlist_entry": ["Ten wpis dotyczy innej klientki."]}

    mine = make(salon)
    # Outside the shift: a warning refuses the visit, and the client keeps waiting.
    assert book(owner, salon, mine, start=at(16, 30)).status_code == 400
    assert Booking.objects.count() == 0
    assert set(listed(owner)) == {entry.pk, mine.pk}


@pytest.mark.django_db(transaction=True)
def test_two_people_booking_one_entry_at_once_save_one_visit(salon, make_member):
    membership = Membership.objects.get(user=make_member(salon.tenant))
    opening_hours(salon.tenant)
    entry = make(salon)
    start = threading.Barrier(2)
    results: list[str] = []

    def save(person, hour):
        try:
            mine = WaitlistEntry.objects.get(pk=entry.pk)
            request = ItemRequest(salon.consultation, person, at(hour), 60)
            start.wait()
            create_visit(membership, VisitData(salon.zofia, [request], waitlist_entry=mine))
            results.append("saved")
        except ValidationError as error:
            results.append(next(iter(cast(dict[str, Any], error.detail))))
        except Exception as error:
            results.append(repr(error))
        finally:
            connection.close()

    # Different people and hours, so only the entry can stop the second visit.
    threads = [
        threading.Thread(target=save, args=args) for args in ((salon.ania, 10), (salon.ola, 14))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["saved", "waitlist_entry"]
    assert Booking.objects.count() == 1


# --- Access and merging ------------------------------------------------------------------------


def test_everyone_who_books_visits_uses_the_whole_list(api_client_for, tenant_a, salon):
    entry = make(salon, people=[salon.ola])
    # Not linked to a person of the team, so she could book nobody; the list is still hers to use.
    own = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_OWN_BOOKINGS])
    none = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.CASH_DESK])

    assert listed(own) == [entry.pk]
    assert (
        own.post(url("contacts", entry), {"result": "thinking"}, format="json").status_code == 201
    )
    assert add(own, salon).status_code == 201
    assert book(own, salon, entry).status_code == 403
    for response in (
        none.get(LIST),
        add(none, salon),
        none.patch(url("detail", entry), {"note": "x"}, format="json"),
        none.post(url("close", entry)),
        none.post(reverse("waitlist-bulk-close"), {"ids": [entry.pk]}, format="json"),
        none.post(url("contacts", entry), {"result": "thinking"}, format="json"),
    ):
        assert response.status_code == 403
    assert APIClient().get(LIST).status_code in (401, 403)


def test_another_salon_neither_sees_nor_changes_an_entry(api_client_for, tenant_b, salon):
    entry = make(salon)
    stranger = api_client_for(tenant_b)

    assert listed(stranger) == []
    assert stranger.post(url("close", entry)).status_code == 404
    assert (
        stranger.post(
            reverse("waitlist-bulk-close"), {"ids": [entry.pk]}, format="json"
        ).status_code
        == 400
    )
    assert set(add(stranger, salon).json()) == {"client", "service"}
    assert "waitlist_entry" in book(stranger, salon, entry).json()
    entry.refresh_from_db()
    assert entry.status == WaitlistStatus.WAITING


def test_merging_clients_moves_the_entries(owner, salon):
    entry = make(salon, client=salon.iwona)

    merged = owner.post(
        reverse("client-merge", args=[salon.zofia.pk]),
        {"other": salon.iwona.pk, "take": []},
        format="json",
    )

    assert merged.status_code == 200, merged.json()
    entry.refresh_from_db()
    assert entry.client == salon.zofia
