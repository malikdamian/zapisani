"""The clients' door to the calendar (ONL-4): the same rules, no exceptions, no names."""

import datetime as dt
import threading
import traceback

import pytest
from django.db import OperationalError, connection
from django.test import RequestFactory
from django.urls import reverse
from psycopg.errors import DeadlockDetected
from simple_history.models import HistoricalRecords

from bookings import visits
from bookings.models import Booking, BookingItem, BookingStatus, BookingWarning, CancelReason
from bookings.online import OnlineRefused, book_online, cancel_online
from bookings.rules import ItemRequest, Refusal, plan_visit
from bookings.visits import VisitData
from scheduling.blocks import block_kinds
from scheduling.models import CalendarBlock, TimeOff, TimeOffKind, TimeOffStatus
from scheduling.opening import opening_hours
from services.models import Resource
from staff.models import StaffService

from .conftest import MONDAY, at

pytestmark = pytest.mark.django_db

SUNDAY = MONDAY + dt.timedelta(days=6)
PAST_MONDAY = dt.date(2026, 3, 16)


def data(salon, start=None, client=None, service=None, person=None) -> VisitData:
    request = ItemRequest(service or salon.manicure, person or salon.ania, start or at(10))
    return VisitData(client or salon.zofia, [request], note="Proszę o ciszę")


def refusal(tenant, visit) -> Refusal:
    with pytest.raises(OnlineRefused) as error:
        book_online(tenant, visit)
    # Whoever logs or shows the error finds nobody's name or hours in it.
    text = "".join(traceback.format_exception(error.value, chain=True))
    assert "Kowal" not in text
    assert "9:00" not in text
    return error.value.refusal


def test_a_client_books_without_a_membership(salon, api_client_for):
    booking = book_online(salon.tenant, data(salon))

    booking.refresh_from_db()
    item = booking.items.get()
    assert (booking.status, booking.source) == ("scheduled", "online")
    assert (booking.created_by, booking.overridden_rules) == (None, "")
    assert (item.staff_member, item.resource) == (salon.ania, salon.table_2)
    assert (item.price, item.duration_minutes) == (salon.manicure.price, 60)
    history = api_client_for(salon.tenant).get(
        reverse("booking-history", kwargs={"pk": booking.pk})
    )
    [entry] = history.json()
    assert (entry["user"], entry["by_client"]) == (None, True)
    assert "Zofia Lis" in [change["new"] for change in entry["changes"]]
    assert "Manicure hybrydowy" in [change["new"] for change in entry["changes"]]


def test_somebody_logged_in_to_the_same_browser_is_not_the_author(salon, make_member):
    request = RequestFactory().get("/")
    request.user = make_member(salon.tenant)
    HistoricalRecords.context.request = request
    try:
        booking = book_online(salon.tenant, data(salon))
        booking.note = "Zmiana w salonie"
        booking.save()
    finally:
        del HistoricalRecords.context.request

    by_staff, by_client = booking.history.all()
    assert (by_client.history_user, by_client.history_change_reason) == (None, "by_client")
    assert (by_staff.history_user, by_staff.history_change_reason) == (request.user, None)


def closed(salon):
    return data(salon, at(10, date=SUNDAY))


def outside_opening_hours(salon):
    salon.shift(salon.ania, date=MONDAY, start=dt.time(17), end=dt.time(22))
    return data(salon, at(18, 30))


def time_off(salon):
    TimeOff.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ania,
        first_day=MONDAY,
        last_day=MONDAY,
        kind=TimeOffKind.VACATION,
        status=TimeOffStatus.APPROVED,
    )
    return data(salon)


def no_shift(salon):
    return data(salon, at(10, date=MONDAY + dt.timedelta(days=1)))


def outside_shift(salon):
    return data(salon, at(16, 30))


def blocked(salon):
    CalendarBlock.objects.create(
        tenant=salon.tenant,
        kind=block_kinds(salon.tenant)[0],
        title="Zebranie",
        starts_at=at(10, 30),
        ends_at=at(11),
        whole_team=True,
    )
    return data(salon)


def not_assigned(salon):
    StaffService.objects.filter(staff_member=salon.ania, service=salon.manicure).delete()
    return data(salon)


@pytest.mark.parametrize(
    "case",
    [closed, outside_opening_hours, time_off, no_shift, outside_shift, blocked, not_assigned],
    ids=lambda case: case.__name__,
)
def test_a_warning_for_staff_refuses_a_client(salon, case):
    visit = case(salon)
    plan = plan_visit(salon.tenant, visit.items)
    assert plan.errors == []
    assert BookingWarning[case.__name__.upper()] in plan.warning_codes.split(",")

    assert refusal(salon.tenant, visit) == Refusal.UNAVAILABLE
    assert not Booking.objects.exists()


def test_a_past_hour_is_refused(salon):
    salon.shift(salon.ania, date=PAST_MONDAY)

    assert refusal(salon.tenant, data(salon, at(10, date=PAST_MONDAY))) == Refusal.UNAVAILABLE


@pytest.mark.parametrize("busy", ["person", "stations"])
def test_a_taken_time(salon, busy):
    if busy == "person":
        book_online(salon.tenant, data(salon, client=salon.iwona))
    else:
        Resource.objects.filter(pk=salon.table_1.pk).update(is_archived=True)
        book_online(salon.tenant, data(salon, client=salon.iwona, person=salon.ola))

    assert refusal(salon.tenant, data(salon, at(10, 30))) == Refusal.TAKEN
    assert Booking.objects.count() == 1


def test_a_service_without_a_length_cannot_be_booked(salon):
    assert refusal(salon.tenant, data(salon, service=salon.consultation)) == Refusal.INVALID


@pytest.mark.django_db(transaction=True)
def test_two_clients_at_once_get_one_visit(salon):
    # A salon has its opening hours long before two people book at once.
    opening_hours(salon.tenant)
    start = threading.Barrier(2)
    results: list[str] = []

    def book(client):
        try:
            start.wait()
            book_online(salon.tenant, data(salon, client=client))
            results.append("saved")
        except OnlineRefused as refused:
            results.append(refused.refusal)
        except Exception as error:
            results.append(repr(error))
        finally:
            connection.close()

    threads = [
        threading.Thread(target=book, args=(client,)) for client in (salon.zofia, salon.iwona)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["saved", "taken"]
    assert BookingItem.objects.filter(is_active=True).count() == 1


def test_a_booking_stopped_by_a_deadlock_finds_the_time_taken(salon, monkeypatch):
    """Postgres stops one of two parallel saves; the other one has the time now."""
    write_items = visits._write_items
    calls: list[int] = []

    def deadlock_once(booking, plan):
        calls.append(booking.pk)
        if len(calls) == 1:
            error = OperationalError("deadlock detected")
            error.__cause__ = DeadlockDetected("deadlock detected")
            raise error
        if len(calls) == 2:
            monkeypatch.setattr(visits, "_write_items", write_items)
            book_online(salon.tenant, data(salon, client=salon.iwona))
        write_items(booking, plan)

    monkeypatch.setattr(visits, "_write_items", deadlock_once)

    assert refusal(salon.tenant, data(salon)) == Refusal.TAKEN
    assert len(calls) == 2


# --- Cancelling --------------------------------------------------------------------------------


def test_a_client_cancels_and_the_time_is_free_again(salon, api_client_for):
    booking = book_online(salon.tenant, data(salon))

    cancelled = cancel_online(booking)

    assert (cancelled.status, cancelled.cancel_reason) == ("cancelled_client", CancelReason.CLIENT)
    assert cancelled.status_changed_by is None
    assert not cancelled.items.get().is_active
    history = api_client_for(salon.tenant).get(
        reverse("booking-history", kwargs={"pk": booking.pk})
    )
    assert [entry["by_client"] for entry in history.json()] == [True, True]
    book_online(salon.tenant, data(salon, client=salon.iwona))
    # A second click after the hour went to somebody else.
    again = cancel_online(booking)
    assert (again.status, again.version) == ("cancelled_client", cancelled.version)


def test_a_visit_changed_by_the_salon_meanwhile_can_be_cancelled(salon):
    booking = book_online(salon.tenant, data(salon))
    Booking.objects.filter(pk=booking.pk).update(version=5, status=BookingStatus.CONFIRMED)

    assert cancel_online(booking).status == BookingStatus.CANCELLED_CLIENT


@pytest.mark.parametrize("status", ["completed", "cancelled_salon", "no_show", "deleted"])
def test_a_closed_visit_cannot_be_cancelled(salon, status):
    booking = book_online(salon.tenant, data(salon))
    Booking.objects.filter(pk=booking.pk).update(status=status)

    with pytest.raises(OnlineRefused) as error:
        cancel_online(booking)

    assert error.value.refusal == Refusal.CLOSED
    booking.refresh_from_db()
    assert booking.status == status


def test_a_visit_that_has_started_cannot_be_cancelled(salon):
    booking = book_online(salon.tenant, data(salon))
    BookingItem.objects.update(starts_at=at(10, date=PAST_MONDAY), ends_at=at(11, date=PAST_MONDAY))

    with pytest.raises(OnlineRefused) as error:
        cancel_online(booking)

    assert error.value.refusal == Refusal.CLOSED
