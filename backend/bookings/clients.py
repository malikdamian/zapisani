"""Visits seen from the client's side (CAL-7): the card's counters, the quick search and merging."""

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Count, Min, Prefetch, Q
from django.utils import timezone

from clients.merge import on_merge
from clients.models import Client
from clients.removal import Person, clear, on_removal
from sales.clients import client_spend
from sales.models import SaleItem

from .add_ons import own_minutes, total, with_add_ons
from .models import Booking, BookingItem, BookingStatus

UPCOMING = (BookingStatus.SCHEDULED, BookingStatus.CONFIRMED)
TREATMENTS = 10


@dataclass
class VisitSummary:
    next_visit: dt.datetime | None
    completed: int
    no_shows: int
    # Sales not voided, plus the prices of visits completed before checkout existed.
    spent: Decimal | None


def next_visits(
    clients: Iterable[Client], now: dt.datetime | None = None
) -> dict[int, BookingItem]:
    """The first service of each client's next planned visit."""
    items = (
        BookingItem.objects.filter(
            booking__client__in=list(clients),
            booking__status__in=UPCOMING,
            starts_at__gte=now or timezone.now(),
        )
        .select_related("booking")
        .order_by("starts_at", "pk")
    )
    found: dict[int, BookingItem] = {}
    for item in items:
        found.setdefault(item.booking.client_id, item)
    return found


def previous_treatments(booking: Booking) -> list[Booking]:
    """The client's latest completed visits before this one, whoever did them."""
    start = booking.items.aggregate(start=Min("starts_at"))["start"]
    visits = (
        Booking.objects.filter(
            tenant=booking.tenant, client=booking.client, status=BookingStatus.COMPLETED
        )
        .exclude(pk=booking.pk)
        .annotate(first_start=Min("items__starts_at"))
    )
    if start is not None:
        visits = visits.filter(first_start__lt=start)
    return list(
        visits.order_by("-first_start", "-pk").prefetch_related("items__service")[:TREATMENTS]
    )


def summary(client: Client, now: dt.datetime | None = None) -> VisitSummary:
    counts = Booking.objects.filter(client=client).aggregate(
        completed=Count("pk", filter=Q(status=BookingStatus.COMPLETED)),
        no_shows=Count("pk", filter=Q(status=BookingStatus.NO_SHOW)),
    )
    # Visits completed before checkout existed have no sale; their prices still count.
    without_sale = BookingItem.objects.filter(
        booking__client=client, booking__status=BookingStatus.COMPLETED
    ).exclude(booking__sales__is_voided=False)
    upcoming = next_visits([client], now).get(client.pk)
    return VisitSummary(
        next_visit=upcoming.starts_at if upcoming else None,
        completed=counts["completed"],
        no_shows=counts["no_shows"],
        spent=client_spend(client) + total(with_add_ons(without_sale)),
    )


@dataclass
class LastService:
    """What a client had and paid the last time she had a service (UX-4)."""

    service: int
    staff_member: int
    starts_at: dt.datetime
    # Without the add-ons of that visit.
    duration_minutes: int
    price: Decimal


def last_services(client: Client) -> list[LastService]:
    """The latest completed visit of each service, to suggest its price and length.

    The price is the one before discounts, as the client's discount is taken again at checkout.
    A free service says nothing about the price, so an earlier visit is used instead.
    """
    items = (
        BookingItem.objects.filter(booking__client=client, booking__status=BookingStatus.COMPLETED)
        .order_by("-starts_at", "-pk")
        .prefetch_related(
            "add_ons",
            Prefetch(
                "sale_items",
                queryset=SaleItem.objects.filter(sale__is_voided=False).select_related(
                    "package_payment"
                ),
                to_attr="sold",
            ),
        )
    )
    found: dict[int, LastService] = {}
    for item in items:
        price = _paid(item)
        if price and item.service_id not in found:
            found[item.service_id] = LastService(
                item.service_id, item.staff_member_id, item.starts_at, own_minutes(item), price
            )
    return list(found.values())


def _paid(item: BookingItem) -> Decimal | None:
    sold: list[SaleItem] = getattr(item, "sold", [])
    if sold:
        # What a karnet covered has the value of its treatment, not the service's price.
        priced = not sold[0].is_free and not hasattr(sold[0], "package_payment")
        return sold[0].list_price if priced else None
    # Completed before checkout existed: a range does not say what was paid.
    return item.price if item.price_max is None else None


@on_merge
def move_visits(kept: Client, merged: Client) -> None:
    """The merged client's visits become the kept client's (CLI-5)."""
    for booking in Booking.objects.filter(client=merged):
        booking.client = kept
        booking.version += 1
        booking.save()


@on_removal
def clear_visit_notes(person: Person) -> None:
    clear(Booking.objects.filter(client__in=person.ids), note="", cancel_note="")
