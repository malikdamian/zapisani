"""The month view of the calendar (CAL-12): who works each day, her visits and her free time."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from core.models import Membership, Perm
from core.permissions import sees_everyone
from scheduling.blocks import Occurrence, occurrences
from scheduling.models import ClosedDay, TimeOffStatus
from scheduling.opening import opening
from scheduling.shifts import own_people, shifts_between
from scheduling.time_off import between

from .models import ACTIVE_STATUSES, BookingItem

Span = tuple[dt.datetime, dt.datetime]


@dataclass
class PersonDay:
    staff_member: int
    hours: list[tuple[dt.time, dt.time]] = field(default_factory=list)
    absent: bool = False
    absence_kind: str | None = None
    visits: int = 0
    free_minutes: int = 0


@dataclass
class MonthDay:
    date: dt.date
    opens_at: dt.time | None
    closes_at: dt.time | None
    closed_day: str | None
    people: list[PersonDay]
    blocks: list[Occurrence]


def _merged(spans: list[Span]) -> list[Span]:
    result: list[Span] = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def _free_minutes(shifts: list[Span], busy: list[Span]) -> int:
    """Shift time not taken by a visit or a block."""
    taken = _merged(busy)
    free = dt.timedelta()
    for start, end in shifts:
        free += end - start
        for busy_start, busy_end in taken:
            overlap = min(end, busy_end) - max(start, busy_start)
            if overlap > dt.timedelta():
                free -= overlap
    return int(free.total_seconds() // 60)


def month_days(membership: Membership, first: dt.date, last: dt.date) -> list[MonthDay]:
    """Every day from ``first`` to ``last``: opening, whole-team blocks and the people who work,
    are away or have visits. Counts and free time use only visits that take time (ADR 003)."""
    tenant = membership.tenant
    zone = ZoneInfo(tenant.time_zone)
    # Without the right to everyone's visits: only the member's own days.
    shown = None if sees_everyone(membership) else own_people(membership)

    def moment(date: dt.date, time: dt.time) -> dt.datetime:
        return dt.datetime.combine(date, time, zone)

    range_start = moment(first, dt.time())
    range_end = moment(last + dt.timedelta(days=1), dt.time())
    people: dict[tuple[dt.date, int], PersonDay] = {}

    def person(date: dt.date, staff_member: int) -> PersonDay:
        return people.setdefault((date, staff_member), PersonDay(staff_member))

    shifts: dict[tuple[dt.date, int], list[Span]] = defaultdict(list)
    for shift in shifts_between(tenant, first, last).order_by("date", "start_time"):
        person(shift.date, shift.staff_member_id).hours.append((shift.start_time, shift.end_time))
        shifts[shift.date, shift.staff_member_id].append(
            (moment(shift.date, shift.start_time), moment(shift.date, shift.end_time))
        )

    # The kind of an absence is shown only to who plans everyone and to the person herself.
    planner = membership.has_perm(Perm.EDIT_ALL_SCHEDULES)
    for row in between(tenant, first, last).filter(status=TimeOffStatus.APPROVED):
        own = row.staff_member.membership_id == membership.pk
        away_day = max(row.first_day, first)
        while away_day <= min(row.last_day, last):
            away = person(away_day, row.staff_member_id)
            away.absent = True
            away.absence_kind = row.kind if planner or own else None
            away_day += dt.timedelta(days=1)

    busy: dict[tuple[dt.date, int], list[Span]] = defaultdict(list)
    visits: dict[tuple[dt.date, int], set[int]] = defaultdict(set)
    items = BookingItem.objects.for_tenant(tenant).filter(
        starts_at__lt=range_end, ends_at__gt=range_start, booking__status__in=ACTIVE_STATUSES
    )
    for item in items.values("booking_id", "staff_member_id", "starts_at", "ends_at"):
        date = item["starts_at"].astimezone(zone).date()
        if first <= date <= last:
            visits[date, item["staff_member_id"]].add(item["booking_id"])
        busy[date, item["staff_member_id"]].append((item["starts_at"], item["ends_at"]))

    blocks = occurrences(tenant, range_start, range_end)
    team_blocks: dict[dt.date, list[Occurrence]] = defaultdict(list)
    for offset in range((last - first).days + 1):
        date = first + dt.timedelta(days=offset)
        day_start, day_end = moment(date, dt.time()), moment(date + dt.timedelta(days=1), dt.time())
        for block in blocks:
            if block.starts_at < day_end and block.ends_at > day_start and block.people is None:
                team_blocks[date].append(block)

    for (date, staff_member), booked in visits.items():
        person(date, staff_member).visits = len(booked)
    for (date, staff_member), day in people.items():
        if day.absent:
            day.hours = []
            continue
        taken = busy[date, staff_member] + [
            (block.starts_at, block.ends_at) for block in blocks if block.covers(staff_member)
        ]
        day.free_minutes = _free_minutes(shifts[date, staff_member], taken)

    if shown is not None:
        people = {key: day for key, day in people.items() if key[1] in shown}
    hours = opening(tenant, first, last)
    names = dict(
        ClosedDay.objects.for_tenant(tenant)
        .filter(date__range=(first, last), is_archived=False)
        .values_list("date", "name")
    )
    by_date: dict[dt.date, list[PersonDay]] = defaultdict(list)
    for (date, _staff_member), day in sorted(people.items()):
        by_date[date].append(day)
    result = []
    for offset in range((last - first).days + 1):
        date = first + dt.timedelta(days=offset)
        open_hours = hours.hours_on(date)
        result.append(
            MonthDay(
                date=date,
                opens_at=open_hours[0] if open_hours else None,
                closes_at=open_hours[1] if open_hours else None,
                closed_day=names.get(date),
                people=by_date[date],
                blocks=team_blocks[date],
            )
        )
    return result
