"""The free starts for several people and days (ONL-1). MONDAY is 15 March 2027, 9-17."""

import datetime as dt

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from bookings.free_times import Part, load_schedule
from bookings.models import Booking, BookingItem
from bookings.rules import ItemRequest, plan_visit
from scheduling.blocks import block_kinds
from scheduling.models import (
    CalendarBlock,
    ClosedDay,
    OpeningHours,
    TimeOff,
    TimeOffKind,
    TimeOffStatus,
)
from scheduling.opening import opening_hours
from services.models import Resource, ResourceType, Service
from staff.models import StaffMember, StaffService

from .conftest import MONDAY, WARSAW, at

pytestmark = pytest.mark.django_db

DAY = dt.timedelta(days=1)
# The clocks go forward on this Sunday.
SPRING_FORWARD = dt.date(2027, 3, 28)


def book(salon, start, end, person=None, resource=None) -> Booking:
    booking = Booking.objects.create(tenant=salon.tenant, client=salon.iwona)
    BookingItem.objects.create(
        tenant=salon.tenant,
        booking=booking,
        service=salon.manicure,
        staff_member=person or salon.ania,
        resource=resource,
        starts_at=start,
        ends_at=end,
        duration_minutes=int((end - start).total_seconds() // 60),
        price=100,
    )
    return booking


def block(salon, start, end, *people, **fields) -> CalendarBlock:
    row = CalendarBlock.objects.create(
        tenant=salon.tenant,
        kind=block_kinds(salon.tenant)[0],
        title="Zebranie",
        starts_at=start,
        ends_at=end,
        **fields,
    )
    row.staff_members.set(people)
    return row


def starts(salon, *parts, person=None, date=MONDAY, step=5, moving=None) -> list[str]:
    person = person or salon.ania
    schedule = load_schedule(
        salon.tenant, [person], date, date, [part.service for part in parts], moving
    )
    found = schedule.starts(person, date, parts, step)
    return [start.astimezone(WARSAW).strftime("%H:%M") for start in found]


def test_the_number_of_queries_depends_on_neither_days_nor_people(salon):
    people = [salon.ania, salon.ola]
    people += [
        StaffMember.objects.create(tenant=salon.tenant, first_name=name) for name in ("Ewa", "Iga")
    ]
    for person in people[2:]:
        salon.shift(person)
    for person in people:
        for offset in range(1, 14):
            salon.shift(person, date=MONDAY + offset * DAY)
        block(salon, at(12), at(13), person, rrule="FREQ=DAILY")
        book(salon, at(15), at(16), person)

    # The first read of a new salon creates its opening hours.
    opening_hours(salon.tenant)

    def queries(of: list[StaffMember], days: int) -> int:
        with CaptureQueriesContext(connection) as made:
            last = MONDAY + (days - 1) * DAY
            schedule = load_schedule(salon.tenant, of, MONDAY, last, [salon.manicure])
            for person in of:
                for offset in range(days):
                    assert (
                        schedule.starts(person, MONDAY + offset * DAY, [Part(salon.manicure, 60)])
                        or (MONDAY + offset * DAY).weekday() == 6
                    )
        return len(made)

    one = queries([salon.ania], 1)

    assert queries([salon.ania], 14) == one
    assert queries(people, 1) == one
    assert queries(people, 14) == one


def test_a_start_is_offered_exactly_when_it_can_be_saved_without_a_warning(salon):
    lamps = ResourceType.objects.create(tenant=salon.tenant, name="Lampa")
    lamp = Resource.objects.create(tenant=salon.tenant, resource_type=lamps, name="Lampa 1")
    peeling = Service.objects.create(
        tenant=salon.tenant,
        category=salon.manicure.category,
        name="Peeling",
        duration_minutes=30,
        price=80,
        resource_type=lamps,
    )
    StaffService.objects.create(tenant=salon.tenant, staff_member=salon.ania, service=peeling)
    book(salon, at(10), at(10, 40), resource=salon.table_1)
    book(salon, at(13, 30), at(14), person=salon.ola, resource=lamp)
    block(salon, at(12), at(12, 20), salon.ania)
    monday = opening_hours(salon.tenant)[0]
    OpeningHours.objects.filter(pk=monday.pk).update(
        is_closed=False, opens_at=dt.time(9, 30), closes_at=dt.time(16, 45)
    )
    parts = [Part(salon.manicure, 45), Part(peeling, 30)]

    offered = starts(salon, *parts)

    possible = []
    moment = at(9)
    while moment <= at(16):
        plan = plan_visit(
            salon.tenant,
            [
                ItemRequest(salon.manicure, salon.ania, moment, 45),
                ItemRequest(peeling, salon.ania, moment + dt.timedelta(minutes=45), 30),
            ],
        )
        if not plan.errors and not plan.warnings:
            possible.append(moment.strftime("%H:%M"))
        moment += dt.timedelta(minutes=5)
    assert offered == possible
    assert offered[0] == "10:40"
    assert "13:15" in offered  # The lamp is needed only from 14:00.
    assert "13:00" not in offered
    assert offered[-1] == "15:30"


def test_two_services_share_the_only_station_one_after_another(salon):
    salon.table_2.is_archived = True
    salon.table_2.save()
    book(salon, at(9), at(11), person=salon.ola, resource=salon.table_1)

    found = starts(salon, Part(salon.manicure, 60), Part(salon.manicure, 60))

    assert found[0] == "11:00"
    assert found[-1] == "15:00"


def test_a_type_without_stations_is_never_free(salon):
    for table in (salon.table_1, salon.table_2):
        table.is_archived = True
        table.save()

    assert starts(salon, Part(salon.manicure, 60)) == []
    assert starts(salon, Part(salon.pedicure, 90)) != []


def test_the_page_offers_quarters_of_the_clock(salon):
    tuesday = MONDAY + DAY
    salon.shift(salon.ania, date=tuesday, start=dt.time(8, 50), end=dt.time(10, 20))

    assert starts(salon, Part(salon.consultation, 45), date=tuesday, step=15) == [
        "09:00",
        "09:15",
        "09:30",
    ]


def test_days_without_work_have_no_starts(salon):
    part = Part(salon.consultation, 30)
    TimeOff.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ola,
        first_day=MONDAY,
        last_day=MONDAY,
        kind=TimeOffKind.VACATION,
        status=TimeOffStatus.APPROVED,
    )

    assert starts(salon, part, date=MONDAY + DAY) == []
    assert starts(salon, part, person=salon.ola) == []
    assert starts(salon, part) != []
    ClosedDay.objects.create(tenant=salon.tenant, date=MONDAY, name="Remont")
    assert starts(salon, part) == []


def test_the_moved_visit_counts_as_free(salon):
    booking = book(salon, at(9), at(17), resource=salon.table_1)
    part = Part(salon.manicure, 60)

    assert starts(salon, part) == []
    assert starts(salon, part, moving=booking)[0] == "09:00"


def test_the_night_of_the_spring_change_is_an_hour_shorter(salon):
    sunday = opening_hours(salon.tenant)[6]
    OpeningHours.objects.filter(pk=sunday.pk).update(
        is_closed=False, opens_at=dt.time(0), closes_at=dt.time(23)
    )
    salon.shift(salon.ania, date=SPRING_FORWARD, start=dt.time(0), end=dt.time(4))

    found = starts(
        salon,
        Part(salon.consultation, 60),
        Part(salon.manicure, 60),
        date=SPRING_FORWARD,
        step=15,
    )

    assert found == ["00:00", "00:15", "00:30", "00:45", "01:00"]


def test_visits_of_another_salon_do_not_count(salon, tenant_b):
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Ewa")

    schedule = load_schedule(salon.tenant, [stranger], MONDAY, MONDAY, [salon.manicure])

    assert schedule.starts(stranger, MONDAY, [Part(salon.manicure, 60)]) == []
