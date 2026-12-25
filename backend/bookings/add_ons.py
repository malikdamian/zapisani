"""Add-ons of the services of a visit (ADR 015)."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import QuerySet
from django.utils.translation import gettext as _

from services.models import AddOn, Service

from .models import BookingItem, BookingItemAddOn


@dataclass
class AddOnRequest:
    """An add-on of one service as the form sends it. None keeps what the visit has, or copies
    the list for an add-on that is new on the visit."""

    add_on: AddOn
    # "Dodaj bez wydłużania": the price is added and the time stays.
    without_time: bool | None = None
    price: Decimal | None = None


@dataclass
class PlannedAddOn:
    add_on: AddOn
    name: str
    price: Decimal
    extra_minutes: int


def total(items: Iterable[BookingItem]) -> Decimal:
    """What services of a visit cost with their add-ons, at the lowest price of a range."""
    return sum((item.price + add_ons_total(item) for item in items), Decimal(0))


def add_ons_total(item: BookingItem) -> Decimal:
    return sum((add_on.price for add_on in item.add_ons.all()), Decimal(0))


def with_add_ons(items: QuerySet[BookingItem]) -> QuerySet[BookingItem]:
    return items.prefetch_related("add_ons")


def own_minutes(item: BookingItem) -> int:
    """The length of the service without its add-ons."""
    return item.duration_minutes - sum(add_on.extra_minutes for add_on in item.add_ons.all())


def plan_add_ons(
    service: Service, requests: Sequence[AddOnRequest] | None, row: BookingItem | None
) -> tuple[list[PlannedAddOn], list[str]]:
    """The add-ons the service will have, and why some cannot be there. ``row`` is the service
    on the visit now; with no requests its add-ons stay as they are."""
    present = {item.add_on_id: item for item in row.add_ons.all()} if row is not None else {}
    if requests is None:
        return [
            PlannedAddOn(item.add_on, item.name, item.price, item.extra_minutes)
            for item in present.values()
        ], []
    planned: list[PlannedAddOn] = []
    errors: list[str] = []
    fitting = set(service.add_ons.values_list("pk", flat=True)) if requests else set()
    for request in requests:
        add_on = request.add_on
        if any(other.add_on == add_on for other in planned):
            errors.append(_("%(name)s is on the list twice.") % {"name": add_on.name})
            continue
        kept = present.get(add_on.pk)
        if kept is None and add_on.is_archived:
            errors.append(_("%(name)s is archived.") % {"name": add_on.name})
        elif kept is None and add_on.pk not in fitting:
            errors.append(
                _("%(name)s does not fit %(service)s.")
                % {"name": add_on.name, "service": service.name}
            )
        else:
            planned.append(_planned(request, kept))
    return planned, errors


def _planned(request: AddOnRequest, kept: BookingItemAddOn | None) -> PlannedAddOn:
    add_on = request.add_on
    copied = kept or add_on
    minutes = copied.extra_minutes
    if request.without_time:
        minutes = 0
    elif request.without_time is False and not minutes:
        minutes = add_on.extra_minutes
    price = copied.price if request.price is None else request.price
    return PlannedAddOn(add_on, copied.name, price, minutes)


def write_add_ons(item: BookingItem, planned: Collection[PlannedAddOn]) -> None:
    # Not from a prefetch: after a deadlock the visit is saved again with the same objects.
    rows = BookingItemAddOn.objects.filter(booking_item=item)
    present = {row.add_on_id: row for row in rows}
    for wanted in planned:
        row = present.pop(wanted.add_on.pk, None)
        values = (wanted.name, wanted.price, wanted.extra_minutes)
        if row is not None and (row.name, row.price, row.extra_minutes) == values:
            continue
        if row is None:
            row = BookingItemAddOn(tenant=item.tenant, booking_item=item, add_on=wanted.add_on)
        row.name, row.price, row.extra_minutes = values
        row.save()
    for row in present.values():
        row.delete()
