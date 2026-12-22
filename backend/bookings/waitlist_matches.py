"""Who is waiting for a time that has just been freed (WL-3, DECISIONS.md "Waitlist").

Nothing is stored about freed times: matches are worked out from the free starts of the day, so
shifts, blocks, stations and a free gap next to the freed time all count.
"""

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from django.utils import timezone

from core.models import Tenant
from finance.recurring import tenant_today
from scheduling.models import WorkShift
from staff.models import StaffMember, StaffService

from .models import ContactResult, WaitlistEntry, WaitlistStatus
from .rules import free_slots

# "Sprawdź terminy": her first starts in the next days, at most one per person and day.
SLOTS = 5
SLOT_DAYS = 14
# For a service without a length of its own; the visit form then asks for it.
FALLBACK_MINUTES = 60


@dataclass
class Match:
    entry: WaitlistEntry
    starts_at: dt.datetime
    ends_at: dt.datetime
    # She already declined this very start with this person.
    declined: bool


@dataclass
class Slot:
    staff_member: StaffMember
    starts_at: dt.datetime
    ends_at: dt.datetime


def entry_minutes(entry: WaitlistEntry) -> int:
    return entry.duration_minutes or entry.service.duration_minutes or FALLBACK_MINUTES


def _suits(entry: WaitlistEntry, start: dt.datetime, length: dt.timedelta, zone: ZoneInfo) -> bool:
    """Whether the start is within the hours the client asked for."""
    begins, ends = start.astimezone(zone), (start + length).astimezone(zone)
    return (entry.time_from is None or begins.time() >= entry.time_from) and (
        entry.time_to is None or (ends.date() == begins.date() and ends.time() <= entry.time_to)
    )


def matches(
    entries: QuerySet[WaitlistEntry],
    tenant: Tenant,
    person: StaffMember,
    start: dt.datetime,
    end: dt.datetime,
) -> list[Match]:
    """The waiting clients who fit ``person``'s time freed between ``start`` and ``end``, the
    longest waiting first and those who declined this very time last."""
    now = timezone.now()
    if end <= now:
        return []
    zone = ZoneInfo(tenant.time_zone)
    day = start.astimezone(zone).date()
    does = set(
        StaffService.objects.filter(staff_member=person).values_list("service_id", flat=True)
    )
    waiting = entries.filter(
        status=WaitlistStatus.WAITING, date_from__lte=day, date_to__gte=day
    ).select_related("service__resource_type")
    # The free starts are worked out once for each service and length, not for each client.
    starts: dict[tuple[int, int], list[dt.datetime]] = {}
    found: list[Match] = []
    for entry in waiting:
        people = {member.pk for member in entry.staff_members.all()}
        if entry.weekdays and day.weekday() not in entry.weekdays:
            continue
        if person.pk not in people if people else entry.service_id not in does:
            continue
        minutes = entry_minutes(entry)
        key = (entry.service_id, minutes)
        if key not in starts:
            starts[key] = free_slots(tenant, person, entry.service, day, minutes)
        length = dt.timedelta(minutes=minutes)
        fitting = [
            slot
            for slot in starts[key]
            if slot > now and slot < end and start < slot + length
            if _suits(entry, slot, length, zone)
        ]
        if not fitting:
            continue
        # The start that fills the most of the freed time, then the nearest to its beginning: a
        # long free morning before it should not give a start hours earlier.
        best = max(
            fitting,
            key=lambda slot: (min(slot + length, end) - max(slot, start), -abs(slot - start)),
        )
        declined = any(
            contact.result == ContactResult.DECLINED
            and contact.starts_at == best
            and contact.staff_member_id == person.pk
            for contact in entry.contacts.all()
        )
        found.append(Match(entry, best, best + length, declined))
    return sorted(found, key=lambda match: match.declined)


def next_slots(entry: WaitlistEntry) -> list[Slot]:
    """The first free starts that suit one client, also those freed by a schedule change."""
    tenant = entry.tenant
    zone = ZoneInfo(tenant.time_zone)
    now = timezone.now()
    today = tenant_today(tenant)
    first = max(today, entry.date_from)
    last = min(today + dt.timedelta(days=SLOT_DAYS - 1), entry.date_to)
    chosen = {member.pk for member in entry.staff_members.all()}
    people = StaffMember.objects.for_tenant(tenant).filter(is_active=True, takes_bookings=True)
    people = (
        people.filter(pk__in=chosen)
        if chosen
        else people.filter(service_links__service=entry.service_id)
    )
    # Only the days somebody works, so a free fortnight does not cost a search for each day.
    shifts = (
        WorkShift.objects.for_tenant(tenant)
        .filter(staff_member__in=people, date__gte=first, date__lte=last)
        .values_list("date", "staff_member")
        .distinct()
    )
    by_day: dict[dt.date, set[int]] = {}
    for day, member in shifts:
        if not entry.weekdays or day.weekday() in entry.weekdays:
            by_day.setdefault(day, set()).add(member)
    members = {member.pk: member for member in people}
    length = dt.timedelta(minutes=entry_minutes(entry))
    found: list[Slot] = []
    for day in sorted(by_day):
        of_day = []
        for pk in by_day[day]:
            for slot in free_slots(tenant, members[pk], entry.service, day, entry_minutes(entry)):
                if slot > now and _suits(entry, slot, length, zone):
                    of_day.append(Slot(members[pk], slot, slot + length))
                    break
        found += sorted(of_day, key=lambda slot: (slot.starts_at, slot.staff_member.position))
        if len(found) >= SLOTS:
            break
    return found[:SLOTS]
