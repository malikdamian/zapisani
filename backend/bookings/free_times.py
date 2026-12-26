"""Free start times of a visit, for the staff app, the waitlist and the public page (ONL-1).

``load_schedule`` reads everything for several people and a range of days with a fixed number of
queries; ``Schedule.starts`` then calculates in memory. A start offered here passes the schedule
rules of ``plan_visit``; that the person does the services is for the caller to check.
"""

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db.models import Q

from core.models import Tenant
from scheduling.blocks import occurrences
from scheduling.models import WorkShift
from scheduling.opening import Opening, opening
from scheduling.time_off import days_off
from services.models import Resource, Service
from staff.models import StaffMember

from .models import Booking
from .rules import active_items

STAFF_STEP = 5

Span = tuple[dt.datetime, dt.datetime]


@dataclass(frozen=True)
class Part:
    """One service of a visit and its length; the services go one after another."""

    service: Service
    minutes: int


def _free(busy: Iterable[Span], start: dt.datetime, end: dt.datetime) -> bool:
    return not any(begin < end and start < finish for begin, finish in busy)


def _round_up(time: dt.time, step: int) -> int:
    """Minutes from midnight to the first multiple of ``step`` on the clock from ``time`` on."""
    minutes = time.hour * 60 + time.minute + (1 if time.second or time.microsecond else 0)
    return -(-minutes // step) * step


@dataclass(frozen=True)
class Schedule:
    zone: ZoneInfo
    opening: Opening
    days_off: set[tuple[int, dt.date]]
    shifts: dict[tuple[int, dt.date], list[tuple[dt.time, dt.time]]]
    # Visits and blocks of each person.
    busy: dict[int, list[Span]]
    # The stations of each type and the visits at each station.
    units: dict[int, list[int]]
    unit_busy: dict[int, list[Span]]

    def _utc(self, date: dt.date, time: dt.time) -> dt.datetime:
        return dt.datetime.combine(date, time, self.zone).astimezone(dt.UTC)

    def starts(
        self, person: StaffMember, date: dt.date, parts: Sequence[Part], step: int = STAFF_STEP
    ) -> list[dt.datetime]:
        """When the services fit in a row on ``date``: within one shift and the opening hours,
        without the person's other visits and blocks, and with a free station of its own type for
        each service. Every ``step`` minutes on the clock."""
        hours = self.opening.hours_on(date)
        shifts = self.shifts.get((person.pk, date), [])
        if not shifts or hours is None or (person.pk, date) in self.days_off:
            return []
        length = dt.timedelta(minutes=sum(part.minutes for part in parts))
        day = (self._utc(date, dt.time()), self._utc(date + dt.timedelta(days=1), dt.time()))

        def of_day(spans: Iterable[Span]) -> list[Span]:
            return [span for span in spans if span[0] < day[1] and day[0] < span[1]]

        busy = of_day(self.busy.get(person.pk, []))
        # Each service with a station: when it begins and ends in the visit, and the station times.
        stations: list[tuple[dt.timedelta, dt.timedelta, list[list[Span]]]] = []
        before = dt.timedelta()
        for part in parts:
            after = before + dt.timedelta(minutes=part.minutes)
            if part.service.resource_type_id is not None:
                units = self.units.get(part.service.resource_type_id, [])
                stations.append((before, after, [of_day(self.unit_busy[unit]) for unit in units]))
            before = after

        found: list[dt.datetime] = []
        for begins, ends in shifts:
            first = _round_up(max(begins, hours[0]), step)
            last_end = self._utc(date, min(ends, hours[1]))
            if first >= 24 * 60:
                continue
            start = self._utc(date, dt.time(first // 60, first % 60))
            while start + length <= last_end:
                if (
                    start not in found
                    and _free(busy, start, start + length)
                    and all(
                        any(_free(spans, start + begin, start + end) for spans in units)
                        for begin, end, units in stations
                    )
                ):
                    found.append(start)
                start += dt.timedelta(minutes=step)
        return found


def load_schedule(
    tenant: Tenant,
    people: Iterable[StaffMember],
    first: dt.date,
    last: dt.date,
    services: Iterable[Service],
    moving: Booking | None = None,
) -> Schedule:
    """What the free times of ``people`` from ``first`` to ``last`` depend on. The time and
    stations of the visit being moved count as free."""
    zone = ZoneInfo(tenant.time_zone)
    ids = {person.pk for person in people}
    types = {service.resource_type_id for service in services} - {None}
    start = dt.datetime.combine(first, dt.time(), zone)
    end = dt.datetime.combine(last + dt.timedelta(days=1), dt.time(), zone)

    shifts: dict[tuple[int, dt.date], list[tuple[dt.time, dt.time]]] = {}
    for shift in (
        WorkShift.objects.for_tenant(tenant)
        .filter(staff_member__in=ids, date__range=(first, last))
        .order_by("start_time")
    ):
        shifts.setdefault((shift.staff_member_id, shift.date), []).append(
            (shift.start_time, shift.end_time)
        )

    units: dict[int, list[int]] = {}
    unit_busy: dict[int, list[Span]] = {}
    if types:
        for pk, resource_type in (
            Resource.objects.for_tenant(tenant)
            .filter(resource_type__in=types, is_archived=False)
            .values_list("pk", "resource_type")
        ):
            units.setdefault(resource_type, []).append(pk)
            unit_busy[pk] = []

    busy: dict[int, list[Span]] = {pk: [] for pk in ids}
    # Also visits of other people: they keep a station busy.
    for person, unit, begins, ends in (
        active_items(tenant, exclude=moving)
        .filter(Q(staff_member__in=ids) | Q(resource__in=unit_busy.keys()))
        .filter(starts_at__lt=end, ends_at__gt=start)
        .values_list("staff_member", "resource", "starts_at", "ends_at")
    ):
        if person in busy:
            busy[person].append((begins, ends))
        if unit in unit_busy:
            unit_busy[unit].append((begins, ends))
    for block in occurrences(tenant, start, end):
        for pk in ids:
            if block.covers(pk):
                busy[pk].append((block.starts_at, block.ends_at))

    return Schedule(
        zone,
        opening(tenant, first, last),
        days_off(tenant, first, last),
        shifts,
        busy,
        units,
        unit_busy,
    )


def free_slots(
    tenant: Tenant,
    person: StaffMember,
    service: Service,
    date: dt.date,
    duration: int,
    moving: Booking | None = None,
) -> list[dt.datetime]:
    """The free starts of one person for one service on one day."""
    schedule = load_schedule(tenant, [person], date, date, [service], moving)
    return schedule.starts(person, date, [Part(service, duration)])
