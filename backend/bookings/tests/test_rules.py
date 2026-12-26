"""The conflict rules below the API: database constraints, parallel saves, daylight saving."""

import datetime as dt
import threading
from decimal import Decimal
from typing import cast

import pytest
from django.db import IntegrityError, OperationalError, connection, transaction
from psycopg.errors import DeadlockDetected
from rest_framework.exceptions import ValidationError

from bookings import visits
from bookings.free_times import free_slots
from bookings.models import Booking, BookingItem
from bookings.rules import ItemRequest, plan_visit
from bookings.visits import VisitData, create_visit
from core.models import Membership
from scheduling.models import OpeningHours
from scheduling.opening import opening_hours
from staff.models import StaffMember

from .conftest import MONDAY, WARSAW, at

pytestmark = pytest.mark.django_db

# Clocks go forward at 2:00 on the last Sunday of March and back at 3:00 on that of October.
SPRING_FORWARD = dt.date(2027, 3, 28)
FALL_BACK = dt.date(2027, 10, 31)


def item(salon, booking, start, end, person=None, resource=None, active=True) -> BookingItem:
    return BookingItem(
        tenant=salon.tenant,
        booking=booking,
        service=salon.manicure,
        staff_member=person or salon.ania,
        resource=resource,
        starts_at=start,
        ends_at=end,
        duration_minutes=int((end - start).total_seconds() // 60),
        price=Decimal(100),
        is_active=active,
    )


@pytest.fixture
def booking(salon) -> Booking:
    return Booking.objects.create(tenant=salon.tenant, client=salon.zofia)


@pytest.mark.parametrize("same", ["person", "station"])
def test_the_database_refuses_a_double_booking(salon, booking, same):
    resource = salon.table_1
    item(salon, booking, at(10), at(11), resource=resource).save()
    other = salon.ola if same == "station" else salon.ania
    clash = item(salon, booking, at(10, 30), at(11, 30), person=other, resource=resource)
    if same == "person":
        clash.resource = salon.table_2

    with pytest.raises(IntegrityError), transaction.atomic():
        clash.save()


def test_inactive_items_and_back_to_back_items_do_not_clash(salon, booking):
    item(salon, booking, at(10), at(11), resource=salon.table_1).save()

    item(salon, booking, at(10), at(11), resource=salon.table_1, active=False).save()
    item(salon, booking, at(11), at(12), resource=salon.table_1).save()

    assert BookingItem.objects.count() == 3


def test_a_refused_save_still_names_the_busy_person(salon, booking, make_member, monkeypatch):
    """When the check passes but the database refuses (a parallel save won), the error is the
    same as the check's."""
    item(salon, booking, at(10), at(11)).save()
    membership = Membership.objects.get(user=make_member(salon.tenant))
    monkeypatch.setattr(visits, "_check_plan", lambda *args: None)
    request = ItemRequest(salon.consultation, salon.ania, at(10, 30), 30)

    with pytest.raises(ValidationError) as error:
        create_visit(membership, VisitData(salon.iwona, [request]))

    assert error.value.detail == {"items": ["Ania Kowal ma już wizytę 10:00–11:00."]}  # noqa: RUF001
    assert Booking.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_saves_of_the_same_slot_at_once_save_one_visit(salon, make_member):
    membership = Membership.objects.get(user=make_member(salon.tenant))
    # A salon has its opening hours long before two people book at once.
    opening_hours(salon.tenant)
    start = threading.Barrier(2)
    results: list[str] = []

    def book(client):
        try:
            start.wait()
            request = ItemRequest(salon.consultation, salon.ania, at(10), 60)
            create_visit(membership, VisitData(client, [request]))
            results.append("saved")
        except ValidationError as error:
            results.append(str(cast(dict[str, list[str]], error.detail)["items"][0]))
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

    assert sorted(results) == ["Ania Kowal ma już wizytę 10:00–11:00.", "saved"]  # noqa: RUF001
    assert BookingItem.objects.filter(is_active=True).count() == 1


def test_a_save_stopped_by_a_deadlock_is_tried_again(salon, make_member, monkeypatch):
    """Two parallel saves may deadlock on the EXCLUDE check; Postgres stops one of them."""
    membership = Membership.objects.get(user=make_member(salon.tenant))
    write_items = visits._write_items
    calls: list[int] = []

    def deadlock_once(booking, plan):
        calls.append(booking.pk)
        if len(calls) == 1:
            booking.save()
            error = OperationalError("deadlock detected")
            error.__cause__ = DeadlockDetected("deadlock detected")
            raise error
        write_items(booking, plan)

    monkeypatch.setattr(visits, "_write_items", deadlock_once)
    request = ItemRequest(salon.consultation, salon.ania, at(10), 60)

    booking = create_visit(membership, VisitData(salon.zofia, [request]))

    assert len(calls) == 2
    assert list(Booking.objects.values_list("pk", flat=True)) == [booking.pk]
    assert booking.items.count() == 1


# --- Daylight saving ---------------------------------------------------------------------------


def test_a_visit_over_the_spring_change_lasts_its_real_length(salon):
    start = at(1, 30, date=SPRING_FORWARD)

    plan = plan_visit(salon.tenant, [ItemRequest(salon.consultation, salon.ania, start, 60)])

    end = plan.items[0].ends_at
    assert end - start == dt.timedelta(minutes=60)
    assert end.astimezone(WARSAW).time() == dt.time(3, 30)


def test_a_visit_over_the_autumn_change_lasts_its_real_length(salon):
    start = at(1, 30, date=FALL_BACK)

    plan = plan_visit(salon.tenant, [ItemRequest(salon.consultation, salon.ania, start, 120)])

    end = plan.items[0].ends_at
    assert end - start == dt.timedelta(minutes=120)
    assert end.astimezone(WARSAW).time() == dt.time(2, 30)


def test_visits_clash_by_real_time_on_the_autumn_change(salon, booking):
    # 2:30 happens twice; the first visit ends at the first 2:30 (summer time).
    first = at(1, 30, date=FALL_BACK)
    item(salon, booking, first, first + dt.timedelta(hours=1)).save()
    second_half_past_two = dt.datetime(2027, 10, 31, 2, 30, tzinfo=WARSAW, fold=1)

    clash = plan_visit(
        salon.tenant, [ItemRequest(salon.consultation, salon.ania, at(2, 0, date=FALL_BACK), 30)]
    )
    later = plan_visit(
        salon.tenant, [ItemRequest(salon.consultation, salon.ania, second_half_past_two, 30)]
    )

    assert clash.errors == ["Ania Kowal ma już wizytę 1:30–2:30."]  # noqa: RUF001
    assert later.errors == []


def test_free_slots_count_real_minutes_on_the_spring_change(salon):
    sunday = opening_hours(salon.tenant)[6]
    OpeningHours.objects.filter(pk=sunday.pk).update(
        is_closed=False, opens_at=dt.time(0), closes_at=dt.time(23)
    )
    salon.shift(salon.ania, date=SPRING_FORWARD, start=dt.time(0), end=dt.time(4))

    slots = free_slots(salon.tenant, salon.ania, salon.consultation, SPRING_FORWARD, 60)

    # 0:00 to 4:00 on that night is three real hours, so the last hour-long visit starts at 3:00.
    assert slots[0].astimezone(WARSAW).time() == dt.time(0)
    assert slots[-1].astimezone(WARSAW).time() == dt.time(3)
    assert len(slots) == 25


def test_free_slots_need_a_free_station(salon):
    other = Booking.objects.create(tenant=salon.tenant, client=salon.iwona)
    item(salon, other, at(9), at(17), person=salon.ola, resource=salon.table_1).save()
    ewa = StaffMember.objects.create(tenant=salon.tenant, first_name="Ewa")
    item(salon, other, at(9), at(12), person=ewa, resource=salon.table_2).save()

    slots = free_slots(salon.tenant, salon.ania, salon.manicure, MONDAY, 60)

    assert slots[0].astimezone(WARSAW).time() == dt.time(12)
