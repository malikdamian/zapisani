"""The conflict rules of DECISIONS.md for one visit (CAL-1).

Rules 1-2 (a person or a station is never booked twice) are errors: the database refuses them
too (ADR 003), this module only explains them first. Rules 3-4 (schedule, opening hours, time
off, the person does the service) are warnings that ``override_booking_rules`` can accept.
"""

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import Q, QuerySet
from django.utils.translation import gettext as _

from core.models import Tenant
from scheduling.blocks import person_blocks
from scheduling.models import WorkShift
from scheduling.opening import opening
from scheduling.time_off import is_off
from services.models import Resource, Service
from staff.models import StaffMember, StaffService, StaffStation

from .add_ons import AddOnRequest, PlannedAddOn, plan_add_ons
from .models import Booking, BookingItem, BookingWarning

DURATION_STEP = 5
MAX_DURATION = 600
FREE_SLOT_STEP = dt.timedelta(minutes=5)


@dataclass
class ItemRequest:
    """One service of a visit as the form sends it."""

    service: Service
    staff_member: StaffMember
    starts_at: dt.datetime
    duration_minutes: int | None = None
    resource: Resource | None = None
    # A price typed for this visit; None keeps the visit's or copies the price list's.
    price: Decimal | None = None
    # None keeps the add-ons the service has on the visit.
    add_ons: Sequence[AddOnRequest] | None = None


@dataclass
class PlannedItem:
    request: ItemRequest
    ends_at: dt.datetime
    duration_minutes: int
    resource: Resource | None
    # The index of the service in the request; an item with a wrong length is not planned.
    index: int = 0
    add_ons: list[PlannedAddOn] = field(default_factory=list)
    # The row of the visit that already holds this service.
    row: BookingItem | None = None


@dataclass
class Warning:
    code: str
    message: str
    item: int


@dataclass
class Plan:
    items: list[PlannedItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    # The index of the requested service each error belongs to, in step with ``errors``.
    error_items: list[int] = field(default_factory=list)
    warnings: list[Warning] = field(default_factory=list)

    @property
    def warning_codes(self) -> str:
        return ",".join(sorted({warning.code for warning in self.warnings}))


def _hm(moment: dt.datetime | dt.time) -> str:
    """Like "9:30", the time format of the calendar."""
    return f"{moment.hour}:{moment.minute:02d}"


def _span(start: dt.datetime, end: dt.datetime, zone: ZoneInfo) -> str:
    return f"{_hm(start.astimezone(zone))}–{_hm(end.astimezone(zone))}"  # noqa: RUF001


def active_items(tenant: Tenant, exclude: Booking | None = None) -> QuerySet[BookingItem]:
    items = BookingItem.objects.for_tenant(tenant).filter(is_active=True)
    return items.exclude(booking=exclude) if exclude is not None and exclude.pk else items


def overlapping(
    items: QuerySet[BookingItem], start: dt.datetime, end: dt.datetime
) -> QuerySet[BookingItem]:
    return items.filter(starts_at__lt=end, ends_at__gt=start)


def plan_visit(
    tenant: Tenant, requests: Sequence[ItemRequest], booking: Booking | None = None
) -> Plan:
    """Ends, stations, errors and warnings for the services of a visit. Saves nothing."""
    zone = ZoneInfo(tenant.time_zone)
    plan = Plan()
    others = active_items(tenant, booking)
    rows = _rows_of(booking, requests)
    for index, request in enumerate(requests):
        _plan_item(plan, tenant, others, index, request, rows.get(index), zone)
        plan.error_items += [index] * (len(plan.errors) - len(plan.error_items))
    return plan


def _rows_of(booking: Booking | None, requests: Sequence[ItemRequest]) -> dict[int, BookingItem]:
    """The present row of each requested service, by its index. Services go in the order of their
    starts, so a reordered visit keeps what each service has copied."""
    if booking is None or booking.pk is None:
        return {}
    unused = list(booking.items.order_by("position", "pk").prefetch_related("add_ons__add_on"))
    rows: dict[int, BookingItem] = {}
    for index in sorted(range(len(requests)), key=lambda index: (requests[index].starts_at, index)):
        service = requests[index].service
        row = next((row for row in unused if row.service_id == service.pk), None)
        if row is not None:
            unused.remove(row)
            rows[index] = row
    return rows


def _plan_item(
    plan: Plan,
    tenant: Tenant,
    others: QuerySet[BookingItem],
    index: int,
    request: ItemRequest,
    row: BookingItem | None,
    zone: ZoneInfo,
) -> None:
    add_ons, problems = plan_add_ons(request.service, request.add_ons, row)
    plan.errors += problems
    duration = request.duration_minutes or request.service.duration_minutes
    if duration and not request.duration_minutes:
        duration += sum(add_on.extra_minutes for add_on in add_ons)
    if not duration:
        plan.errors.append(_("Enter the length of the visit."))
        return
    if duration % DURATION_STEP or not 0 < duration <= MAX_DURATION:
        plan.errors.append(_("Enter the length in steps of 5 minutes, up to 10 hours."))
        return
    # In UTC: adding minutes to a local time is wrong on daylight-saving days.
    start = request.starts_at.astimezone(dt.UTC)
    end = start + dt.timedelta(minutes=duration)
    earlier = plan.items
    _check_person(plan, others, request, start, end, earlier, zone)
    resource = _choose_resource(plan, tenant, others, request, start, end, earlier, zone)
    plan.items.append(PlannedItem(request, end, duration, resource, index, add_ons, row))
    plan.warnings += [
        Warning(code, message, index)
        for code, message in warnings_for(
            tenant, request.staff_member, request.service, start, end, zone
        )
    ]


def _check_person(
    plan: Plan,
    others: QuerySet[BookingItem],
    request: ItemRequest,
    start: dt.datetime,
    end: dt.datetime,
    earlier: Iterable[PlannedItem],
    zone: ZoneInfo,
) -> None:
    person = request.staff_member
    busy = overlapping(others.filter(staff_member=person), start, end).first()
    if busy is None:
        busy_here = next(
            (
                item
                for item in earlier
                if item.request.staff_member == person
                and item.request.starts_at < end
                and start < item.ends_at
            ),
            None,
        )
        if busy_here is not None:
            span = _span(busy_here.request.starts_at, busy_here.ends_at, zone)
            plan.errors.append(
                _("%(person)s already has a visit %(span)s.") % {"person": person, "span": span}
            )
        return
    plan.errors.append(
        _("%(person)s already has a visit %(span)s.")
        % {"person": person, "span": _span(busy.starts_at, busy.ends_at, zone)}
    )


def _choose_resource(
    plan: Plan,
    tenant: Tenant,
    others: QuerySet[BookingItem],
    request: ItemRequest,
    start: dt.datetime,
    end: dt.datetime,
    earlier: Iterable[PlannedItem],
    zone: ZoneInfo,
) -> Resource | None:
    """The chosen station, or the person's own unit when free, otherwise any free unit."""
    station_type = request.service.resource_type
    if station_type is None:
        return None
    units = list(
        Resource.objects.for_tenant(tenant).filter(resource_type=station_type, is_archived=False)
    )
    busy = set(
        overlapping(others.filter(resource__in=units), start, end).values_list(
            "resource_id", flat=True
        )
    ) | {
        item.resource.pk
        for item in earlier
        if item.resource is not None and item.request.starts_at < end and start < item.ends_at
    }
    span = _span(start, end, zone)
    if request.resource is not None:
        if request.resource.resource_type_id != station_type.pk or request.resource.is_archived:
            plan.errors.append(
                _("%(unit)s is not a %(type)s station.")
                % {"unit": request.resource, "type": station_type}
            )
        elif request.resource.pk in busy:
            plan.errors.append(
                _("%(unit)s is busy %(span)s.") % {"unit": request.resource, "span": span}
            )
        return request.resource
    own = set(
        StaffStation.objects.filter(
            staff_member=request.staff_member, resource_type=station_type
        ).values_list("resource_id", flat=True)
    )
    free = [unit for unit in units if unit.pk not in busy]
    free.sort(key=lambda unit: unit.pk not in own)
    if free:
        return free[0]
    plan.errors.append(
        _("All %(type)s stations are busy %(span)s (%(units)s).")
        % {"type": station_type, "span": span, "units": ", ".join(str(unit) for unit in units)}
    )
    return None


def warnings_for(
    tenant: Tenant,
    person: StaffMember,
    service: Service,
    start: dt.datetime,
    end: dt.datetime,
    zone: ZoneInfo,
) -> list[tuple[str, str]]:
    """Rules 3 and 4: (code, message) for each one the visit breaks."""
    result: list[tuple[str, str]] = []
    local_start, local_end = start.astimezone(zone), end.astimezone(zone)
    date = local_start.date()
    hours = opening(tenant, date, date).hours_on(date)
    if hours is None:
        result.append((BookingWarning.CLOSED, _("The salon is closed that day.")))
    elif not (hours[0] <= local_start.time() and local_end.time() <= hours[1]) or (
        local_end.date() != date
    ):
        span = f"{_hm(hours[0])}–{_hm(hours[1])}"  # noqa: RUF001
        result.append(
            (
                BookingWarning.OUTSIDE_OPENING_HOURS,
                _("The salon is open %(span)s that day.") % {"span": span},
            )
        )
    if is_off(person, date):
        result.append(
            (BookingWarning.TIME_OFF, _("%(person)s is off that day.") % {"person": person})
        )
    else:
        shifts = list(
            WorkShift.objects.filter(staff_member=person, date=date).order_by("start_time")
        )
        if not shifts:
            result.append(
                (
                    BookingWarning.NO_SHIFT,
                    _("%(person)s does not work that day.") % {"person": person},
                )
            )
        elif not _covered(shifts, local_start, local_end):
            span = ", ".join(
                f"{_hm(shift.start_time)}–{_hm(shift.end_time)}"  # noqa: RUF001
                for shift in shifts
            )
            result.append(
                (
                    BookingWarning.OUTSIDE_SHIFT,
                    _("%(person)s works %(span)s that day. The visit is outside the schedule.")
                    % {"person": person, "span": span},
                )
            )
    for block in person_blocks(tenant, person, start, end):
        title = block.block.title
        if block.block.all_day:
            message = _("%(person)s has a block all day: %(title)s.") % {
                "person": person,
                "title": title,
            }
        else:
            message = _("%(person)s has a block: %(title)s %(span)s.") % {
                "person": person,
                "title": title,
                "span": _span(block.starts_at, block.ends_at, zone),
            }
        result.append((BookingWarning.BLOCKED, message))
    if not StaffService.objects.filter(staff_member=person, service=service).exists():
        result.append(
            (
                BookingWarning.NOT_ASSIGNED,
                _("%(person)s does not do %(service)s.") % {"person": person, "service": service},
            )
        )
    return result


def _covered(shifts: list[WorkShift], start: dt.datetime, end: dt.datetime) -> bool:
    """Whether back-to-back shifts cover the whole visit (local times of one day)."""
    if end.date() != start.date():
        return False
    covered_until, wanted_until = start.time(), end.time()
    for shift in shifts:
        if shift.start_time > covered_until:
            return False
        covered_until = max(covered_until, shift.end_time)
        if covered_until >= wanted_until:
            return True
    return False


def free_slots(
    tenant: Tenant,
    person: StaffMember,
    service: Service,
    date: dt.date,
    duration: int,
    moving: Booking | None = None,
) -> list[dt.datetime]:
    """Start times on ``date`` when the service fits: in the person's shifts, without her other
    visits and blocks, with a free station when the service needs one. Every 5 minutes. The time
    and station of the visit being moved count as free."""
    zone = ZoneInfo(tenant.time_zone)
    if opening(tenant, date, date).hours_on(date) is None or is_off(person, date):
        return []
    length = dt.timedelta(minutes=duration)
    shifts = WorkShift.objects.filter(staff_member=person, date=date).order_by("start_time")
    day_start = dt.datetime.combine(date, dt.time(), zone)
    day_end = dt.datetime.combine(date + dt.timedelta(days=1), dt.time(), zone)
    items = active_items(tenant, exclude=moving).filter(
        starts_at__lt=day_end, ends_at__gt=day_start
    )
    person_busy = [(item.starts_at, item.ends_at) for item in items.filter(staff_member=person)]
    person_busy += [
        (block.starts_at, block.ends_at)
        for block in person_blocks(tenant, person, day_start, day_end)
    ]
    units: list[int] = []
    unit_busy: dict[int, list[tuple[dt.datetime, dt.datetime]]] = {}
    if service.resource_type is not None:
        units = list(
            Resource.objects.for_tenant(tenant)
            .filter(resource_type=service.resource_type, is_archived=False)
            .values_list("pk", flat=True)
        )
        unit_busy = {unit: [] for unit in units}
        for item in items.filter(Q(resource__in=units)):
            assert item.resource_id is not None
            unit_busy[item.resource_id].append((item.starts_at, item.ends_at))

    def clashes(spans: Iterable[tuple[dt.datetime, dt.datetime]], start: dt.datetime) -> bool:
        return any(begin < start + length and start < finish for begin, finish in spans)

    slots: list[dt.datetime] = []
    for shift in shifts:
        start = dt.datetime.combine(date, shift.start_time, zone).astimezone(dt.UTC)
        shift_end = dt.datetime.combine(date, shift.end_time, zone).astimezone(dt.UTC)
        while start + length <= shift_end:
            free_unit = not units or any(not clashes(unit_busy[unit], start) for unit in units)
            if not clashes(person_busy, start) and free_unit and start not in slots:
                slots.append(start)
            start += FREE_SLOT_STEP
    return slots
