"""Do rozliczenia (CHK-4, W62): past visits still open, closed or marked as no-show at once."""

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Min, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException

from bookings.models import Booking, BookingItem, BookingStatus
from bookings.visits import EDITABLE_STATUSES, VersionConflict, change_status
from core.models import Membership, Perm
from staff.models import StaffMember

from .checkout import (
    ItemInput,
    PaymentInput,
    SaleInput,
    create_sale,
    own_staff_member,
    visit_day,
)
from .models import Sale, SaleItemKind

ZERO = Decimal(0)


@dataclass
class BulkVisit:
    booking: Booking
    version: int
    method: str = ""
    # Typed list prices of services with a price range, by the visit service's id.
    prices: dict[int, Decimal] = field(default_factory=dict)


@dataclass
class Problem:
    booking: int
    messages: list[str]


class BulkRefused(Exception):
    """Nothing was saved, because these visits could not be."""

    def __init__(self, problems: list[Problem]) -> None:
        super().__init__(problems)
        self.problems = problems


def to_close(
    membership: Membership,
    staff_member: StaffMember | None = None,
    date_after: dt.date | None = None,
    date_before: dt.date | None = None,
) -> QuerySet[Booking]:
    """Visits that started before now and are still scheduled or confirmed, oldest first.
    Without ``manage_all_bookings`` only the person's own visits."""
    tenant = membership.tenant
    zone = ZoneInfo(tenant.time_zone)
    bookings = (
        Booking.objects.for_tenant(tenant)
        .filter(status__in=EDITABLE_STATUSES)
        .annotate(first_start=Min("items__starts_at"))
        .filter(first_start__lt=timezone.now())
    )
    if date_after is not None:
        bookings = bookings.filter(
            first_start__gte=dt.datetime.combine(date_after, dt.time(), zone)
        )
    if date_before is not None:
        end = dt.datetime.combine(date_before + dt.timedelta(days=1), dt.time(), zone)
        bookings = bookings.filter(first_start__lt=end)
    if staff_member is not None:
        bookings = bookings.filter(items__staff_member=staff_member)
    if not membership.has_perm(Perm.MANAGE_ALL_BOOKINGS):
        own = own_staff_member(membership)
        if own is None or not membership.has_perm(Perm.MANAGE_OWN_BOOKINGS):
            return bookings.none()
        others = BookingItem.objects.exclude(staff_member=own).values("booking_id")
        bookings = bookings.exclude(pk__in=others)
    return bookings.distinct().order_by("first_start", "pk")


def _messages(detail: Any) -> list[str]:
    if isinstance(detail, dict):
        return [message for value in detail.values() for message in _messages(value)]
    if isinstance(detail, list):
        return [message for value in detail for message in _messages(value)]
    return [str(detail)]


def _run(visits: Sequence[BulkVisit], save: Any) -> list[Any]:
    """Runs ``save`` for every visit in one transaction: all of them, or none (W62)."""
    results: list[Any] = []
    problems: list[Problem] = []
    with transaction.atomic():
        for visit in visits:
            try:
                results.append(save(visit))
            except VersionConflict:
                problems.append(
                    Problem(visit.booking.pk, [_("The visit changed meanwhile. Refresh the list.")])
                )
            except APIException as error:
                problems.append(Problem(visit.booking.pk, _messages(error.detail)))
        if problems:
            transaction.set_rollback(True)
    if problems:
        raise BulkRefused(problems)
    return results


def close_visits(membership: Membership, visits: Iterable[BulkVisit]) -> list[Sale]:
    """One sale per visit at its list prices (a range uses the typed price) and one method,
    dated on the visit's day, so its revenue lands on that day in Kasa."""
    received_by = own_staff_member(membership)

    def close(visit: BulkVisit) -> Sale:
        booking = visit.booking
        items = list(booking.items.order_by("position", "pk"))
        prices = [
            visit.prices.get(item.pk) if item.price_max is not None else item.price
            for item in items
        ]
        total = sum((price or ZERO for price in prices), ZERO)
        data = SaleInput(
            items=[
                ItemInput(
                    kind=SaleItemKind.SERVICE,
                    booking_item=item,
                    list_price=price if item.price_max is not None else None,
                )
                for item, price in zip(items, prices, strict=True)
            ],
            payments=[PaymentInput(visit.method, total)] if total > 0 else [],
            received_by=received_by,
            booking=booking,
            version=visit.version,
        )
        return create_sale(membership, data, on_date=visit_day(booking))

    return _run(list(visits), close)


def mark_no_shows(membership: Membership, visits: Iterable[BulkVisit]) -> list[Booking]:
    def mark(visit: BulkVisit) -> Booking:
        return change_status(membership, visit.booking, visit.version, BookingStatus.NO_SHOW)

    return _run(list(visits), mark)
