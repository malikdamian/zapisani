"""Visits seen from the client's side (CAL-7): the card's counters, the quick search and merging."""

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from clients.merge import on_merge
from clients.models import Client
from sales.clients import client_spend

from .models import Booking, BookingItem, BookingStatus

UPCOMING = (BookingStatus.SCHEDULED, BookingStatus.CONFIRMED)


@dataclass
class VisitSummary:
    next_visit: dt.datetime | None
    completed: int
    no_shows: int
    # Sales not voided, plus the prices of visits completed before checkout existed.
    spent: Decimal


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


def summary(client: Client, now: dt.datetime | None = None) -> VisitSummary:
    counts = Booking.objects.filter(client=client).aggregate(
        completed=Count("pk", filter=Q(status=BookingStatus.COMPLETED)),
        no_shows=Count("pk", filter=Q(status=BookingStatus.NO_SHOW)),
    )
    # Visits completed before checkout existed have no sale; their prices still count.
    without_sale = (
        BookingItem.objects.filter(booking__client=client, booking__status=BookingStatus.COMPLETED)
        .exclude(booking__sales__is_voided=False)
        .aggregate(total=Sum("price"))["total"]
    )
    upcoming = next_visits([client], now).get(client.pk)
    return VisitSummary(
        next_visit=upcoming.starts_at if upcoming else None,
        completed=counts["completed"],
        no_shows=counts["no_shows"],
        spent=client_spend(client) + (without_sale or Decimal(0)),
    )


@on_merge
def move_visits(kept: Client, merged: Client) -> None:
    """The merged client's visits become the kept client's (CLI-5)."""
    for booking in Booking.objects.filter(client=merged):
        booking.client = kept
        booking.version += 1
        booking.save()
