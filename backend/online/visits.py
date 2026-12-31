"""Booking and cancelling by a client (DECISIONS.md, "Online booking"; ADR 016)."""

import datetime as dt
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Max, Min, Q, QuerySet, Sum
from django.utils import timezone

from bookings.models import ACTIVE_STATUSES, Booking, BookingItem, BookingSource, BookingStatus
from bookings.online import OnlineRefused, book_online, cancel_online
from bookings.rules import ItemRequest, overlapping
from bookings.visits import VisitData
from clients.consents import record_consents
from clients.models import Client, ConsentChannel, ConsentPurpose, ConsentSource
from clients.text import fold
from core.history import changes_by_client
from core.models import Tenant
from messaging.confirmations import confirm_online_visit
from services.models import Service
from staff.models import StaffMember

from .links import booking_id
from .models import OnlineBookingSettings, OnlineRequest, RememberedPhone
from .times import OnlineTimes, booking_window

OPEN_STATUSES = (BookingStatus.SCHEDULED, BookingStatus.CONFIRMED)


class VisitProblem(StrEnum):
    # No proof of a phone, or it has ended.
    PHONE_NEEDED = "phone_needed"
    # The salon wants this client to call.
    BLOCKED = "blocked"
    TOO_MANY_VISITS = "too_many_visits"
    SAME_SERVICE = "same_service"
    OVERLAPPING = "overlapping"
    TAKEN = "taken"
    LINK_ENDED = "link_ended"
    TOO_LATE = "too_late"


class VisitNotPossible(Exception):
    def __init__(self, problem: VisitProblem) -> None:
        super().__init__(problem.value)
        self.problem = problem


@dataclass(frozen=True)
class OnlineVisit:
    """What the client chose. Prices and lengths come from the price list."""

    services: Sequence[Service]
    # Everybody who may do the visit: one person, or all of them for "Dowolna".
    people: Sequence[StaffMember]
    starts_at: dt.datetime
    first_name: str
    last_name: str
    note: str = ""
    wants_promotions: bool = False


def book(
    online: OnlineBookingSettings, phone: RememberedPhone, key: uuid.UUID, visit: OnlineVisit
) -> Booking:
    """Saves the client, her consent, the visit and its confirmation, or nothing."""
    tenant = online.tenant
    # Each phone has its own keys, so a key cannot show somebody else's visit.
    key = uuid.uuid5(key, phone.phone)
    with transaction.atomic(), changes_by_client():
        # One online booking of a salon at a time: a double tap, the limits and a new client's
        # card all depend on what another request may be saving now.
        online = OnlineBookingSettings.objects.select_for_update().get(pk=online.pk)
        known = OnlineRequest.objects.filter(tenant=tenant, key=key).first()
        if known is not None:
            return known.booking
        _check_client(online, phone.phone, visit)
        people = _free_people(online, visit)
        client = _client(tenant, phone.phone, visit)
        booking = _book_first_free(tenant, client, visit, people)
        OnlineRequest.objects.create(tenant=tenant, key=key, booking=booking)
        if phone.client is None:
            phone.client = client
            phone.save()
        confirm_online_visit(booking)
    return booking


# Any: mypy does not see the annotations through a function.
def _online_visits(tenant: Tenant, phone: str) -> QuerySet[Any]:
    return (
        Booking.objects.for_tenant(tenant)
        .filter(source=BookingSource.ONLINE, client__phone=phone)
        .annotate(start=Min("items__starts_at"), end=Max("items__ends_at"))
    )


def _check_client(online: OnlineBookingSettings, phone: str, visit: OnlineVisit) -> None:
    clients = Client.objects.for_tenant(online.tenant).filter(phone=phone)
    if clients.filter(online_blocked_at__isnull=False).exists():
        raise VisitNotPossible(VisitProblem.BLOCKED)
    visits = _online_visits(online.tenant, phone)
    still_open = visits.filter(status__in=OPEN_STATUSES, start__gt=timezone.now())
    if still_open.count() >= online.max_open_visits:
        raise VisitNotPossible(VisitProblem.TOO_MANY_VISITS)
    near = dt.timedelta(days=online.same_service_days)
    same = BookingItem.objects.filter(
        booking__in=visits.filter(status__in=ACTIVE_STATUSES).values("pk"),
        service__in=visit.services,
        starts_at__gt=visit.starts_at - near,
        starts_at__lt=visit.starts_at + near,
    )
    if near and same.exists():
        raise VisitNotPossible(VisitProblem.SAME_SERVICE)
    # Last, because another hour helps only here. Only visits booked online count: the answer must
    # not reveal those booked in the salon. A family with one number may come at the same time.
    length = dt.timedelta(minutes=sum(service.duration_minutes or 0 for service in visit.services))
    planned = BookingItem.objects.filter(
        booking__in=visits.filter(status__in=OPEN_STATUSES).values("pk")
    )
    names = overlapping(planned, visit.starts_at, visit.starts_at + length).values_list(
        "booking__client__first_name", "booking__client__last_name"
    )
    if _name(visit.first_name, visit.last_name) in {_name(*name) for name in names}:
        raise VisitNotPossible(VisitProblem.OVERLAPPING)


def _free_people(online: OnlineBookingSettings, visit: OnlineVisit) -> list[StaffMember]:
    """Who can do the visit at this hour, those with the fewest booked minutes that day first.
    An hour the page did not offer has nobody."""
    zone = ZoneInfo(online.tenant.time_zone)
    date = visit.starts_at.astimezone(zone).date()
    window = booking_window(online)
    if not window.first <= date <= window.last:
        raise VisitNotPossible(VisitProblem.TAKEN)
    times = OnlineTimes(online.tenant, window, visit.services, visit.people, date, date)
    free = [person for person in visit.people if visit.starts_at in times.of(person, date)]
    if not free:
        raise VisitNotPossible(VisitProblem.TAKEN)
    midnight = dt.datetime.combine(date, dt.time(), zone)
    booked = dict(
        BookingItem.objects.filter(
            staff_member__in=free,
            is_active=True,
            starts_at__gte=midnight,
            starts_at__lt=dt.datetime.combine(date + dt.timedelta(days=1), dt.time(), zone),
        )
        .values_list("staff_member")
        .annotate(minutes=Sum("duration_minutes"))
        .order_by()
    )
    # The sort keeps the salon's order of people for equal minutes.
    return sorted(free, key=lambda person: booked.get(person.pk, 0))


def _client(tenant: Tenant, phone: str, visit: OnlineVisit) -> Client:
    """Her card, or a new one. On an existing card only the consent may change."""
    name = _name(visit.first_name, visit.last_name)
    cards = (
        Client.objects.for_tenant(tenant)
        .filter(phone=phone, is_archived=False, merged_into__isnull=True)
        .annotate(
            latest=Max("bookings__items__starts_at", filter=Q(bookings__status__in=ACTIVE_STATUSES))
        )
    )
    fitting = [card for card in cards if _name(card.first_name, card.last_name) == name]
    never = dt.datetime.min.replace(tzinfo=dt.UTC)
    client: Client | None = max(
        fitting, key=lambda card: (card.latest or never, card.pk), default=None
    )
    if client is None:
        client = Client.objects.create(
            tenant=tenant, first_name=visit.first_name, last_name=visit.last_name, phone=phone
        )
    if visit.wants_promotions:
        # An empty box is no answer: it does not take back an earlier consent.
        answer = {
            "channel": ConsentChannel.SMS,
            "purpose": ConsentPurpose.MARKETING,
            "granted": True,
        }
        record_consents(client, [answer], user=None, source=ConsentSource.ONLINE)
    return client


def _name(first_name: str, last_name: str) -> str:
    return " ".join(fold(f"{first_name} {last_name}").split())


def _book_first_free(
    tenant: Tenant, client: Client, visit: OnlineVisit, people: Sequence[StaffMember]
) -> Booking:
    for person in people:
        start = visit.starts_at
        items = []
        for service in visit.services:
            items.append(ItemRequest(service, person, start))
            start += dt.timedelta(minutes=service.duration_minutes or 0)
        try:
            return book_online(tenant, VisitData(client, items, note=visit.note))
        except OnlineRefused:
            # Somebody took her time a moment ago; the next person may still be free.
            continue
    raise VisitNotPossible(VisitProblem.TAKEN)


def own_visits(phone: RememberedPhone) -> list[Booking]:
    """Visits booked online from this number, the next one first and then the last ones. Not those
    booked in the salon: families share numbers."""
    visits = (
        _online_visits(phone.tenant, phone.phone)
        .filter(status__in=ACTIVE_STATUSES, start__isnull=False)
        .select_related("tenant")
        .prefetch_related("items__service", "items__staff_member")
    )
    now = timezone.now()
    ahead = visits.filter(start__gt=now).order_by("start", "pk")
    return [*ahead, *visits.filter(start__lte=now).order_by("-start", "-pk")[:10]]


def visit_of_link(tenant: Tenant, key: str) -> Booking:
    """The visit of a link in a message. The link ends when the visit starts."""
    pk = booking_id(key)
    visit = (
        Booking.objects.for_tenant(tenant)
        .filter(pk=pk)
        .exclude(status=BookingStatus.DELETED)
        .annotate(start=Min("items__starts_at"))
        .filter(start__gt=timezone.now())
        .select_related("tenant")
        .prefetch_related("items__service", "items__staff_member")
        .first()
        if pk is not None
        else None
    )
    if visit is None:
        raise VisitNotPossible(VisitProblem.LINK_ENDED)
    return visit


def cancel_until(online: OnlineBookingSettings, start: dt.datetime) -> dt.datetime:
    return start - dt.timedelta(hours=online.cancel_limit_hours)


def cancel(online: OnlineBookingSettings, key: str) -> Booking:
    """Cancels the visit of a link. A second click changes nothing."""
    visit = visit_of_link(online.tenant, key)
    if visit.status in OPEN_STATUSES:
        start = min(item.starts_at for item in visit.items.all())
        if timezone.now() > cancel_until(online, start):
            raise VisitNotPossible(VisitProblem.TOO_LATE)
        try:
            cancel_online(visit)
        except OnlineRefused:
            # The salon changed it in this moment.
            raise VisitNotPossible(VisitProblem.LINK_ENDED) from None
    return visit_of_link(online.tenant, key)
