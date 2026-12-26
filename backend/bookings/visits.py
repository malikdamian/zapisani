"""Saving visits and changing their status (CAL-1, DECISIONS.md "Appointment statuses").

Staff come through functions that take a ``Membership`` and check its permissions; clients through
``online.py``. Both use the same rules and writes below (ADR 016).
"""

import datetime as dt
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.models import Min, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _
from psycopg.errors import DeadlockDetected
from rest_framework.exceptions import PermissionDenied, ValidationError

from clients.models import Client
from core.models import Membership, Perm, Tenant, User
from core.permissions import sees_everyone
from messaging.visit_changes import after_move, after_salon_cancel
from sales.no_shows import give_back_no_show, lock_packages, take_no_show

from .add_ons import write_add_ons
from .models import (
    ACTIVE_STATUSES,
    CANCELLED_STATUSES,
    Booking,
    BookingItem,
    BookingSource,
    BookingStatus,
    CancelReason,
    WaitlistEntry,
)
from .rules import ItemRequest, Plan, Refusal, plan_visit
from .waitlist import check_bookable, mark_booked

S = BookingStatus

# Completing goes through checkout (``complete_by_checkout``), never through a status change.
TRANSITIONS: dict[str, frozenset[str]] = {
    S.SCHEDULED: frozenset(
        {S.CONFIRMED, S.CANCELLED_CLIENT, S.CANCELLED_SALON, S.NO_SHOW, S.DELETED}
    ),
    S.CONFIRMED: frozenset({S.CANCELLED_CLIENT, S.CANCELLED_SALON, S.NO_SHOW, S.DELETED}),
    S.COMPLETED: frozenset(),
    S.CANCELLED_CLIENT: frozenset({S.SCHEDULED, S.DELETED}),
    S.CANCELLED_SALON: frozenset({S.SCHEDULED, S.DELETED}),
    S.NO_SHOW: frozenset(),
    S.DELETED: frozenset(),
}
# Corrections of a finished visit or a no-show: only with ``correct_bookings``.
CORRECTIONS: dict[str, frozenset[str]] = {
    S.COMPLETED: frozenset(
        {S.SCHEDULED, S.CONFIRMED, S.NO_SHOW, S.CANCELLED_CLIENT, S.CANCELLED_SALON}
    ),
    S.NO_SHOW: frozenset({S.SCHEDULED}),
}
# A reason that names who cancelled fits only the matching status.
REASON_STATUS = {CancelReason.CLIENT: S.CANCELLED_CLIENT, CancelReason.SALON: S.CANCELLED_SALON}
EDITABLE_STATUSES = frozenset({S.SCHEDULED, S.CONFIRMED})


def open_visits(tenant: Tenant, day: dt.date) -> tuple[int, int]:
    """How many visits of the day are neither checked out nor cancelled: those that have started,
    and those still to come."""
    zone = ZoneInfo(tenant.time_zone)
    starts = (
        Booking.objects.for_tenant(tenant)
        .filter(status__in=EDITABLE_STATUSES)
        .annotate(first_start=Min("items__starts_at"))
        .filter(
            first_start__gte=dt.datetime.combine(day, dt.time(), zone),
            first_start__lt=dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), zone),
        )
        .values_list("first_start", flat=True)
    )
    now = timezone.now()
    started = sum(1 for start in starts if start < now)
    return started, len(starts) - started


ITEM_CONSTRAINTS = "bookings_item_staff_free, bookings_item_resource_free"


class VersionConflict(Exception):
    """The visit changed after the client read it (ADR 008): the API answers 409."""

    def __init__(self, booking: Booking) -> None:
        super().__init__(booking.pk)
        self.booking = booking


class VisitRefused(ValidationError):
    """The texts are for staff and may name a person; ``refusal`` is safe to show to anyone."""

    def __init__(self, detail: dict[str, list[str]], refusal: Refusal) -> None:
        super().__init__(detail)
        self.refusal = refusal


@dataclass
class VisitData:
    client: Client
    items: Sequence[ItemRequest]
    note: str = ""
    source: str = BookingSource.STAFF
    # Booked from the waitlist: the visit takes the client off it.
    waitlist_entry: WaitlistEntry | None = None


@dataclass
class VisitChanges:
    """A PATCH: only the parts that were sent are not None."""

    version: int
    client: Client | None = None
    items: Sequence[ItemRequest] | None = None
    note: str | None = None


def visible_visits[Q: QuerySet[Booking]](membership: Membership, bookings: Q) -> Q:
    """Everyone's visits, or only those with a service of the member's own."""
    if sees_everyone(membership):
        return bookings
    own = BookingItem.objects.filter(staff_member__membership=membership)
    return bookings.filter(pk__in=own.values("booking_id"))


def check_may_change(
    membership: Membership, people: Iterable[int], starts: Iterable[dt.datetime]
) -> None:
    """Raises PermissionDenied unless the member may book or change visits of ``people``
    starting at ``starts`` (both the old and the new times of a change)."""
    if membership.has_perm(Perm.MANAGE_ALL_BOOKINGS):
        return
    own = getattr(membership, "staff_member", None)
    if not membership.has_perm(Perm.MANAGE_OWN_BOOKINGS) or own is None or set(people) - {own.pk}:
        raise PermissionDenied(_("You can change only your own visits."))
    if any(start < timezone.now() for start in starts):
        raise PermissionDenied(_("Only people who manage all visits can change past visits."))


def refuse_problems(plan: Plan) -> None:
    """Raises VisitRefused for an error or a warning."""
    if plan.errors:
        raise VisitRefused({"items": plan.errors}, plan.refusal)
    if plan.warnings:
        messages = [warning.message for warning in plan.warnings]
        raise VisitRefused({"warnings": messages}, Refusal.UNAVAILABLE)


def _check_plan(plan: Plan, membership: Membership, accept_warnings: bool) -> None:
    if plan.errors or not accept_warnings:
        refuse_problems(plan)
    elif plan.warnings and not membership.has_perm(Perm.OVERRIDE_BOOKING_RULES):
        raise ValidationError(
            {"accept_warnings": [_("You cannot save a visit despite the warnings.")]}
        )


def _write_items(booking: Booking, plan: Plan) -> None:
    """Puts the planned services on the visit in the order of their starts, so ``position``
    follows ``starts_at``. The row that already holds a service keeps its copied price."""
    ordered = sorted(plan.items, key=lambda planned: (planned.request.starts_at, planned.index))
    kept = [planned.row for planned in ordered if planned.row is not None]
    _check_records_stay(booking, kept)
    unused = [row for row in booking.items.order_by("position", "pk") if row not in kept]
    rows = [
        planned.row or (unused.pop(0) if unused else BookingItem(booking=booking))
        for planned in ordered
    ]
    with connection.cursor() as cursor:
        # Two rows of the visit may swap their times: the slots are checked once all are written.
        cursor.execute(f"SET CONSTRAINTS {ITEM_CONSTRAINTS} DEFERRED")
    for position, (item, planned) in enumerate(zip(rows, ordered, strict=True)):
        request = planned.request
        if item.pk is None or item.service_id != request.service.pk:
            # The price is copied once, so a later price list change does not alter the visit.
            item.price = request.service.price
            item.price_max = request.service.price_max
        if request.price is not None:
            item.price, item.price_max = request.price, None
        item.tenant = booking.tenant
        item.position = position
        item.service = request.service
        item.staff_member = request.staff_member
        item.resource = planned.resource
        item.starts_at = request.starts_at
        item.ends_at = planned.ends_at
        item.duration_minutes = planned.duration_minutes
        item.is_active = booking.is_active
        item.save()
        write_add_ons(item, planned.add_ons)
    for item in unused:
        write_add_ons(item, [])
        item.delete()
    with connection.cursor() as cursor:
        cursor.execute(f"SET CONSTRAINTS {ITEM_CONSTRAINTS} IMMEDIATE")


def _check_records_stay(booking: Booking, kept: Collection[BookingItem]) -> None:
    """A service with a treatment record stays on the visit: the record belongs to it."""
    recorded = booking.items.filter(treatment_record__isnull=False).select_related("service")
    gone = [item.service.name for item in recorded if item not in kept]
    if gone:
        raise ValidationError(
            {
                "items": [
                    _("%(services)s: this service has a treatment record, so it must stay.")
                    % {"services": ", ".join(gone)}
                ]
            }
        )


def _current_requests(booking: Booking) -> list[ItemRequest]:
    return [
        ItemRequest(
            item.service, item.staff_member, item.starts_at, item.duration_minutes, item.resource
        )
        for item in booking.items.select_related("service", "staff_member", "resource")
    ]


def _start_and_services(requests: Iterable[ItemRequest]) -> tuple[dt.datetime | None, set[int]]:
    requests = list(requests)
    start = min((request.starts_at for request in requests), default=None)
    return start, {request.service.pk for request in requests}


def _save_or_explain(
    booking: Booking, requests: Sequence[ItemRequest], save: Callable[[], None]
) -> None:
    """Runs ``save``; when the database refuses a taken slot (ADR 003), says which one.

    Two people may book the same slot at once: both pass the check, and the second write
    waits for the first and then breaks the EXCLUDE constraint.
    """
    existed = booking.pk is not None
    for attempt in range(2):
        try:
            with transaction.atomic():
                save()
            return
        except OperationalError as error:
            # Both writes may wait for each other on the EXCLUDE check, and Postgres stops one.
            # Saving again waits for the other one and then fails like any taken slot.
            if attempt or not isinstance(error.__cause__, DeadlockDetected):
                raise
            if not existed:
                booking.pk = None
                booking._state.adding = True
        except IntegrityError as error:
            if "bookings_item_" not in str(error):
                raise
            if not existed:
                booking.pk = None
            plan = plan_visit(booking.tenant, requests, booking if existed else None)
            raise VisitRefused(
                {"items": plan.errors or [_("This time has just been booked by someone else.")]},
                Refusal.TAKEN,
            ) from error


def create_visit(membership: Membership, data: VisitData, accept_warnings: bool = False) -> Booking:
    check_may_change(
        membership,
        [request.staff_member.pk for request in data.items],
        [request.starts_at for request in data.items],
    )
    if data.waitlist_entry is not None:
        check_bookable(data.waitlist_entry, data.client)
    return save_new_visit(
        membership.tenant,
        data,
        membership.user,
        lambda plan: _check_plan(plan, membership, accept_warnings),
    )


def save_new_visit(
    tenant: Tenant, data: VisitData, user: User | None, check: Callable[[Plan], None]
) -> Booking:
    """Plans and writes a visit; ``check`` raises unless the plan may be saved."""
    plan = plan_visit(tenant, data.items)
    check(plan)
    booking = Booking(
        tenant=tenant,
        client=data.client,
        note=data.note,
        source=data.source,
        is_online_news=data.source == BookingSource.ONLINE,
        created_by=user,
        overridden_rules=plan.warning_codes,
    )

    def save() -> None:
        booking.save()
        _write_items(booking, plan)
        if data.waitlist_entry is not None:
            mark_booked(data.waitlist_entry, booking)

    _save_or_explain(booking, data.items, save)
    return booking


def visit_day(booking: Booking) -> dt.date:
    first = min(item.starts_at for item in booking.items.all())
    return timezone.localdate(first, timezone=ZoneInfo(booking.tenant.time_zone))


def _lock(booking: Booking, version: int | None) -> Booking:
    """The visit locked for the change; VersionConflict when someone changed it meanwhile."""
    locked = Booking.objects.select_for_update().get(pk=booking.pk)
    if version is not None and locked.version != version:
        raise VersionConflict(locked)
    return locked


def update_visit(
    membership: Membership,
    booking: Booking,
    changes: VisitChanges,
    accept_warnings: bool = False,
) -> Booking:
    with transaction.atomic():
        booking = _lock(booking, changes.version)
        current = _current_requests(booking)
        if booking.status == S.DELETED:
            raise ValidationError({"status": [_("A deleted visit cannot be changed.")]})
        moving = changes.items is not None or changes.client is not None
        if moving and booking.status not in EDITABLE_STATUSES:
            raise ValidationError(
                {"status": [_("Only planned visits can be moved. Restore the visit first.")]}
            )
        new = list(changes.items) if changes.items is not None else []
        check_may_change(
            membership,
            [request.staff_member.pk for request in [*current, *new]],
            [request.starts_at for request in [*current, *new]],
        )
        plan: Plan | None = None
        if changes.items is not None:
            plan = plan_visit(booking.tenant, changes.items, booking)
            _check_plan(plan, membership, accept_warnings)
            booking.overridden_rules = plan.warning_codes
            if _start_and_services(new) != _start_and_services(current):
                booking.planned_at = timezone.now()
        if changes.client is not None:
            if changes.client != booking.client and (
                booking.items.filter(treatment_record__isnull=False).exists()
                or booking.signed_forms.exists()
            ):
                raise ValidationError(
                    {
                        "client": [
                            _("The visit has a signed form or record, so the client must stay.")
                        ]
                    }
                )
            booking.client = changes.client
        if changes.note is not None:
            booking.note = changes.note
        booking.version += 1

        def save() -> None:
            booking.save()
            if plan is not None:
                _write_items(booking, plan)

        _save_or_explain(booking, new or current, save)
        if plan is not None:
            old_start = min((request.starts_at for request in current), default=None)
            if old_start != min(request.starts_at for request in new):
                after_move(booking, membership.user)
    return booking


def _check_may_price(membership: Membership, booking: Booking) -> None:
    """Who may change or close the visit may change its prices (FIX-3). Staff close their own
    visits also after they started, as ``sales.checkout.check_may_close`` allows."""
    current = _current_requests(booking)
    people = {request.staff_member.pk for request in current}
    own = getattr(membership, "staff_member", None)
    closes_own = (
        membership.has_perm(Perm.CLOSE_VISITS)
        and membership.has_perm(Perm.MANAGE_OWN_BOOKINGS)
        and own is not None
        and not people - {own.pk}
    )
    if not closes_own:
        check_may_change(membership, people, [request.starts_at for request in current])


def change_price(
    membership: Membership,
    booking: Booking,
    version: int,
    item_pk: int,
    price: Decimal,
    add_on_pk: int | None = None,
) -> Booking:
    """The price typed in the visit panel replaces the one copied from the price list, range
    included (FIX-3); checkout starts from it. With ``add_on_pk`` it is the price of that add-on
    of the service."""
    with transaction.atomic():
        booking = _lock(booking, version)
        if booking.status not in EDITABLE_STATUSES:
            raise ValidationError(
                {"status": [_("Only the price of a planned visit can be changed.")]}
            )
        item = booking.items.filter(pk=item_pk).first()
        if item is None:
            raise ValidationError({"item": [_("This service is not on the visit.")]})
        _check_may_price(membership, booking)
        if add_on_pk is not None:
            add_on = item.add_ons.filter(pk=add_on_pk).first()
            if add_on is None:
                raise ValidationError({"add_on": [_("This add-on is not on the visit.")]})
            add_on.price = price
            add_on.save()
        else:
            item.price, item.price_max = price, None
            item.save()
        booking.version += 1
        booking.save()
    return booking


def change_status(
    membership: Membership,
    booking: Booking,
    version: int,
    status: str,
    reason: str = "",
    note: str = "",
    notify_client: bool = False,
    package_items: Collection[int] = (),
) -> Booking:
    """``notify_client`` ("Powiadom klientkę") sends a message when the salon cancels.
    ``package_items`` ("Odlicz zabieg z karnetu") are the visit services for which a no-show takes
    a treatment from a karnet."""
    if package_items and not membership.has_perm(Perm.CLOSE_VISITS):
        raise PermissionDenied(_("Only people who close visits can use a karnet."))

    def check(booking: Booking, correction: bool) -> None:
        if correction and not membership.has_perm(Perm.CORRECT_BOOKINGS):
            raise PermissionDenied(_("Only people who correct visits can change this one."))
        if status == S.DELETED and not membership.has_perm(Perm.DELETE_BOOKINGS):
            raise PermissionDenied(_("Only the owner can delete a visit."))
        current = _current_requests(booking)
        check_may_change(
            membership,
            [request.staff_member.pk for request in current],
            [request.starts_at for request in current],
        )

    with transaction.atomic():
        if package_items or booking.status == S.NO_SHOW:
            lock_packages(booking)
        booking, changed = save_status(
            booking, version, status, check, user=membership.user, reason=reason, note=note
        )
        if changed and status == S.NO_SHOW and package_items:
            take_no_show(booking, package_items, visit_day(booking), membership.user)
        if changed and status == S.CANCELLED_SALON and notify_client:
            after_salon_cancel(booking, membership.user)
    return booking


def save_status(
    booking: Booking,
    version: int | None,
    status: str,
    check: Callable[[Booking, bool], None],
    *,
    user: User | None,
    reason: str = "",
    note: str = "",
) -> tuple[Booking, bool]:
    """The fresh visit, and whether its status changed. ``check(booking, correction)`` raises
    unless the change is allowed. Without a ``version`` the visit may have changed since it was
    read. Call it inside a transaction."""
    booking = _lock(booking, version)
    old = booking.status
    if status == old:
        return booking, False
    if status == S.COMPLETED:
        raise ValidationError({"status": [_("A visit is completed by closing it (Rozlicz).")]})
    if old == S.COMPLETED and booking.sales.filter(is_voided=False).exists():
        raise VisitRefused(
            {"status": [_("Correct the checkout first: voiding it reopens the visit.")]},
            Refusal.CLOSED,
        )
    correction = status in CORRECTIONS.get(old, frozenset())
    if not correction and status not in TRANSITIONS[old]:
        raise VisitRefused(
            {
                "status": [
                    _("A visit with the status “%(old)s” cannot become “%(new)s”.")
                    % {"old": S(old).label, "new": S(status).label}
                ]
            },
            Refusal.CLOSED,
        )
    check(booking, correction)
    if status in CANCELLED_STATUSES:
        if not reason:
            raise ValidationError({"cancel_reason": [_("Choose why the visit is cancelled.")]})
        if REASON_STATUS.get(CancelReason(reason), status) != status:
            raise ValidationError({"cancel_reason": [_("This reason does not fit the status.")]})
        booking.cancel_reason, booking.cancel_note = reason, note
    elif old in CANCELLED_STATUSES:
        booking.cancel_reason, booking.cancel_note = "", ""
    if old == S.NO_SHOW:
        give_back_no_show(booking)
    _save_or_explain(
        booking, _current_requests(booking), lambda: _write_status(booking, status, user)
    )
    return booking, True


def _write_status(booking: Booking, status: str, user: User | None) -> None:
    booking.status = status
    booking.status_changed_at = timezone.now()
    booking.status_changed_by = user
    booking.version += 1
    active = status in ACTIVE_STATUSES
    booking.save()
    for item in booking.items.all():
        if item.is_active != active:
            item.is_active = active
            item.save()


def complete_by_checkout(booking: Booking, version: int, user: User) -> Booking:
    """Checkout completes the visit (DECISIONS.md "Payments"); call it inside its transaction."""
    booking = _lock(booking, version)
    if booking.status not in EDITABLE_STATUSES:
        raise ValidationError(
            {"booking": [_("Only a scheduled or confirmed visit can be closed.")]}
        )
    _write_status(booking, S.COMPLETED, user)
    return booking


def reopen_after_void(booking: Booking, user: User) -> Booking:
    """Voiding the sale returns the completed visit to ``confirmed``."""
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.status == S.COMPLETED:
        _write_status(booking, S.CONFIRMED, user)
    return booking
