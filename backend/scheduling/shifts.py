"""The work schedule: shifts planned a month at a time (SVC-6, ADR 007).

Times are the salon's local times on a date. A day of one person is a "cell" of the month
grid; changes replace the shifts of whole cells.
"""

import calendar
import datetime as dt
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from core.models import Membership, Perm, Tenant
from core.permissions import sees_everyone
from core.tenancy import request_membership
from staff.models import StaffMember

from .models import WorkShift
from .opening import Opening, opening
from .time_off import days_off, is_off

Times = tuple[dt.time, dt.time]
WEEK = dt.timedelta(days=7)
DAY = dt.timedelta(days=1)


def month_range(month: str) -> tuple[dt.date, dt.date]:
    """ "2027-01" → the first and the last day of January 2027."""
    year, number = (int(part) for part in month.split("-"))
    return dt.date(year, number, 1), dt.date(year, number, calendar.monthrange(year, number)[1])


def shifts_between(tenant: Tenant, first: dt.date, last: dt.date) -> QuerySet[WorkShift]:
    return WorkShift.objects.for_tenant(tenant).filter(date__range=(first, last))


def sees_all_schedules(membership: Membership) -> bool:
    """Whether the member sees everyone's shifts and days off; others see only their own."""
    return membership.has_perm(Perm.VIEW_ALL_SCHEDULES) or membership.has_perm(
        Perm.EDIT_ALL_SCHEDULES
    )


class ReadsSchedule(BasePermission):
    """The month schedule and time off; the calendar shows one's own hours without a flag."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        return membership is not None and (
            sees_all_schedules(membership) or membership.has_perm(Perm.EDIT_OWN_SCHEDULE)
        )


def own_people(membership: Membership) -> set[int]:
    """The member as a staff member; empty when the account is linked to nobody."""
    people = StaffMember.objects.for_tenant(membership.tenant).filter(membership=membership)
    return set(people.values_list("pk", flat=True))


def sees_whole_calendar(membership: Membership) -> bool:
    """Whoever books or plans for others sees everyone's hours and blocks in the calendar."""
    return sees_everyone(membership) or sees_all_schedules(membership)


def visible_shifts(membership: Membership, shifts: QuerySet[WorkShift]) -> QuerySet[WorkShift]:
    if sees_all_schedules(membership):
        return shifts
    return shifts.filter(staff_member__membership=membership)


def editable_people(membership: Membership) -> QuerySet[StaffMember] | None:
    """The people whose schedule the member may change; None means everyone."""
    if membership.has_perm(Perm.EDIT_ALL_SCHEDULES):
        return None
    people = StaffMember.objects.for_tenant(membership.tenant)
    if membership.has_perm(Perm.EDIT_OWN_SCHEDULE):
        return people.filter(membership=membership)
    return people.none()


def _hm(time: dt.time) -> str:
    return f"{time:%H:%M}"


@dataclass
class Cell:
    staff_member: StaffMember
    date: dt.date
    shifts: list[Times]


def cell_problems(cell: Cell, hours: Opening) -> list[str]:
    """What is wrong with the shifts of one person on one day (empty when nothing)."""
    problems: list[str] = []
    if cell.shifts and not cell.staff_member.is_active:
        problems.append(_("This person is no longer active."))
    open_hours = hours.hours_on(cell.date)
    ordered = sorted(cell.shifts)
    for start, end in ordered:
        if start >= end:
            problems.append(_("A shift must end after it starts."))
        elif open_hours is None:
            problems.append(_("The salon is closed on this day."))
        elif not hours.allows(cell.date, start, end):
            problems.append(
                _("On this day the salon is open from %(opens)s to %(closes)s.")
                % {"opens": _hm(open_hours[0]), "closes": _hm(open_hours[1])}
            )
    if any(later[0] < earlier[1] for earlier, later in pairwise(ordered)):
        problems.append(_("Shifts of one person cannot overlap."))
    return list(dict.fromkeys(problems))


def save_cells(tenant: Tenant, cells: Iterable[Cell]) -> None:
    """Gives each cell exactly its shifts, changing rows in place so the history stays short."""
    with transaction.atomic():
        for cell in cells:
            existing = list(
                WorkShift.objects.for_tenant(tenant)
                .filter(staff_member=cell.staff_member, date=cell.date)
                .order_by("start_time", "pk")
            )
            wanted = sorted(cell.shifts)
            for shift, (start, end) in zip(existing, wanted, strict=False):
                if (shift.start_time, shift.end_time) != (start, end):
                    shift.start_time, shift.end_time = start, end
                    shift.save()
            for start, end in wanted[len(existing) :]:
                WorkShift.objects.create(
                    tenant=tenant,
                    staff_member=cell.staff_member,
                    date=cell.date,
                    start_time=start,
                    end_time=end,
                )
            for shift in existing[len(wanted) :]:
                shift.delete()


@dataclass
class CopyReport:
    """Days copied, and days left as they were: already planned, the salon is closed, or the
    person has time off."""

    copied: int = 0
    skipped: int = 0


def copy_shifts(
    tenant: Tenant, people: Iterable[StaffMember], pairs: Sequence[tuple[dt.date, dt.date]]
) -> CopyReport:
    """Copies each person's shifts from the source to the target date of each pair.

    A target day that already has shifts is never overwritten.
    """
    report = CopyReport()
    if not pairs:
        return report
    people = [person for person in people if person.is_active]
    dates = {date for pair in pairs for date in pair}
    planned: dict[tuple[int, dt.date], list[Times]] = defaultdict(list)
    shifts = shifts_between(tenant, min(dates), max(dates)).filter(staff_member__in=people)
    for shift in shifts:
        planned[(shift.staff_member_id, shift.date)].append((shift.start_time, shift.end_time))
    targets = [target for _, target in pairs]
    hours = opening(tenant, min(targets), max(targets))
    away = days_off(tenant, min(targets), max(targets))
    copies = []
    for person in people:
        for source, target in pairs:
            times = planned.get((person.pk, source))
            if not times:
                continue
            fits = all(hours.allows(target, start, end) for start, end in times)
            if (person.pk, target) in planned or (person.pk, target) in away or not fits:
                report.skipped += 1
                continue
            copies.append(Cell(person, target, times))
            report.copied += 1
    save_cells(tenant, copies)
    return report


def week_pairs(week_start: dt.date, first: dt.date, last: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Each day of the week starting on ``week_start`` → the same weekday in later weeks of the
    month."""
    pairs = []
    for offset in range(7):
        source = week_start + offset * DAY
        target = source + WEEK
        while target <= last:
            if target >= first:
                pairs.append((source, target))
            target += WEEK
    return pairs


def month_pairs(first: dt.date, last: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Each day of the month → the same weekday in the same week of the month before.

    The last days of a long month take the weekday one week earlier.
    """
    previous_last = first - DAY
    previous_first = previous_last.replace(day=1)
    start = previous_first + ((first.weekday() - previous_first.weekday()) % 7) * DAY
    pairs = []
    for index in range((last - first).days + 1):
        source = start + index * DAY
        while source > previous_last:
            source -= WEEK
        pairs.append((source, first + index * DAY))
    return pairs


def is_working(member: StaffMember, start: dt.datetime, end: dt.datetime) -> bool:
    """Whether the person works the whole time from ``start`` to ``end`` (aware datetimes).

    Back-to-back shifts count as one; a closed day or time off added after planning means not
    working.
    """
    zone = ZoneInfo(member.tenant.time_zone)
    local_start, local_end = start.astimezone(zone), end.astimezone(zone)
    date = local_start.date()
    if local_end.date() != date or local_start >= local_end:
        return False
    if opening(member.tenant, date, date).hours_on(date) is None or is_off(member, date):
        return False
    covered_until, wanted_until = local_start.time(), local_end.time()
    for shift in WorkShift.objects.filter(staff_member=member, date=date).order_by("start_time"):
        if shift.start_time > covered_until:
            break
        covered_until = max(covered_until, shift.end_time)
        if covered_until >= wanted_until:
            return True
    return False


def remove_future_shifts(member: StaffMember) -> None:
    """Removes the shifts after today, e.g. when the person stops working in the salon."""
    today = timezone.localdate(timezone=ZoneInfo(member.tenant.time_zone))
    for shift in WorkShift.objects.filter(staff_member=member, date__gt=today):
        shift.delete()
