"""When a client should come back (DECISIONS.md "Time for the next visit").

The date is the day of a visit plus the interval of its service. Nothing is stored, so a voided or
corrected visit corrects it. The suggested day, the list and the SMS all use this module.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Exists, F, Min, OuterRef, Q, QuerySet, Subquery
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from clients.models import Client
from clients.removal import Person, clear, on_removal
from core.models import Membership, Tenant
from messaging.templates import messaging_settings
from services.models import MAX_RETURN_WEEKS

from .models import (
    Booking,
    BookingItem,
    BookingStatus,
    ReturnDecision,
    WaitlistEntry,
    WaitlistStatus,
)
from .visits import EDITABLE_STATUSES, visit_day

# Later a promotion suits her better.
MAX_WEEKS_LATE = 8
POSTPONE_DAYS = 7


@dataclass(frozen=True)
class Return:
    weeks: int
    day: dt.date


def return_day(visit: dt.date, weeks: int) -> dt.date:
    # Counted in days, not hours, so a clock change in between does not move it.
    return visit + dt.timedelta(weeks=weeks)


def suggested_return(booking: Booking) -> Return | None:
    """With several services the shortest interval counts. A visit that did not happen says
    nothing about the next one."""
    if not booking.is_active:
        return None
    weeks = [item.service.return_weeks for item in booking.items.all()]
    known = [value for value in weeks if value is not None]
    if not known:
        return None
    shortest = min(known)
    return Return(shortest, return_day(visit_day(booking), shortest))


@dataclass(frozen=True)
class DueService:
    item: BookingItem
    visit_day: dt.date
    day: dt.date


@dataclass(frozen=True)
class DueClient:
    client: Client
    # The earliest date first.
    services: list[DueService]

    @property
    def day(self) -> dt.date:
        return self.services[0].day


def due_clients(
    tenant: Tenant, now: dt.datetime | None = None, *, clients: Collection[int] | None = None
) -> list[DueClient]:
    """Clients who should be back and have nothing booked, the earliest date first; with
    ``clients``, only those of them."""
    now = now or timezone.now()
    zone = ZoneInfo(tenant.time_zone)
    today = timezone.localdate(now, timezone=zone)
    earliest = today - dt.timedelta(weeks=MAX_WEEKS_LATE)
    latest = today + dt.timedelta(days=messaging_settings(tenant).return_lead_days)

    items = _last_of_category(tenant, today).filter(booking__client__in=_free(tenant, today))
    if clients is not None:
        items = items.filter(booking__client__in=clients)

    by_client: dict[int, dict[int, DueService]] = defaultdict(dict)
    for item in items.select_related("service", "staff_member", "booking__client"):
        weeks = item.service.return_weeks
        assert weeks is not None
        visit = timezone.localdate(item.starts_at, timezone=zone)
        due = DueService(item, visit, return_day(visit, weeks))
        services = by_client[item.booking.client_id]
        category = item.service.category_id
        # Two services of one category in one visit: the shorter interval, as in "Umów ponownie".
        if category not in services or due.day < services[category].day:
            services[category] = due

    found = []
    for by_category in by_client.values():
        services_due = sorted(
            (due for due in by_category.values() if earliest <= due.day <= latest),
            key=lambda due: (due.day, due.item.pk),
        )
        if services_due:
            found.append(DueClient(services_due[0].item.booking.client, services_due))
    return sorted(found, key=lambda due: (due.day, due.client.pk))


def _last_of_category(tenant: Tenant, today: dt.date) -> QuerySet[BookingItem]:
    """Services with an interval that no later visit of the client replaced in their category,
    also not with a service without one."""
    completed = BookingItem.objects.for_tenant(tenant).filter(
        booking__status=BookingStatus.COMPLETED
    )
    later = completed.filter(
        booking__client=OuterRef("booking__client"),
        service__category=OuterRef("service__category"),
        starts_at__gt=OuterRef("starts_at"),
    ).exclude(booking=OuterRef("booking"))
    oldest = today - dt.timedelta(weeks=MAX_RETURN_WEEKS + MAX_WEEKS_LATE)
    return completed.filter(
        ~Exists(later),
        service__return_weeks__isnull=False,
        starts_at__gte=_midnight(tenant, oldest),
    )


def _midnight(tenant: Tenant, day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.min, tzinfo=ZoneInfo(tenant.time_zone))


def _free(tenant: Tenant, today: dt.date) -> QuerySet[Client]:
    """Clients nobody has to leave alone: nothing booked, not waiting for a time, not hidden."""
    booked = _booked(tenant, today).filter(booking__client=OuterRef("pk"))
    waiting = _waiting(tenant).filter(client=OuterRef("pk"))
    return (
        Client.objects.for_tenant(tenant)
        .filter(~Exists(booked), ~Exists(waiting), is_archived=False, merged_into__isnull=True)
        .exclude(pk__in=_hidden(tenant, today))
    )


def not_due_reason(booking: Booking, now: dt.datetime) -> str:
    """Why nobody should invite the client back after this visit; empty when she is due."""
    client, tenant = booking.client, booking.tenant
    today = timezone.localdate(now, timezone=ZoneInfo(tenant.time_zone))
    if booking.status != BookingStatus.COMPLETED:
        return _("The visit is not closed any more.")
    if client.is_archived:
        return _("The client is archived.")
    if _booked(tenant, today).filter(booking__client=client).exists():
        return _("The client has a visit booked.")
    if _waiting(tenant).filter(client=client).exists():
        return _("The client is on the waitlist.")
    if _hidden(tenant, today).filter(booking__client=client).exists():
        return _("The client was hidden from the list.")
    due = due_clients(tenant, now, clients=[client.pk])
    visits = {service.item.booking_id for found in due for service in found.services}
    return "" if booking.pk in visits else _("The next visit is not due any more.")


def _booked(tenant: Tenant, today: dt.date) -> QuerySet[BookingItem]:
    # From midnight: a client who is here today and not checked out yet has a visit too.
    return BookingItem.objects.for_tenant(tenant).filter(
        booking__status__in=EDITABLE_STATUSES, starts_at__gte=_midnight(tenant, today)
    )


def _waiting(tenant: Tenant) -> QuerySet[WaitlistEntry]:
    return WaitlistEntry.objects.for_tenant(tenant).filter(status=WaitlistStatus.WAITING)


def _hidden(tenant: Tenant, today: dt.date) -> QuerySet[ReturnDecision, Any]:
    """The clients of decisions still in force: no completed visit came after theirs."""
    items = BookingItem.objects.order_by()
    start = items.filter(booking=OuterRef("booking")).values("booking").annotate(v=Min("starts_at"))
    later = items.filter(
        booking__client=OuterRef("booking__client"),
        booking__status=BookingStatus.COMPLETED,
        starts_at__gt=OuterRef("visit_start"),
    ).exclude(booking=OuterRef("booking"))
    return (
        ReturnDecision.objects.for_tenant(tenant)
        .filter(
            Q(hidden_until__isnull=True) | Q(hidden_until__gt=today),
            is_active=True,
            booking__status=BookingStatus.COMPLETED,
        )
        .annotate(visit_start=Subquery(start.values("v")))
        .filter(~Exists(later))
        .order_by()
        .values("booking__client")
    )


def hide(membership: Membership, client: Client, *, postpone: bool, reason: str) -> ReturnDecision:
    """Hides the client until her next completed visit, or for ``POSTPONE_DAYS``."""
    with transaction.atomic():
        # One at a time for a client, so a visit never has two active decisions.
        Client.objects.select_for_update().get(pk=client.pk)
        visit = (
            Booking.objects.filter(client=client, status=BookingStatus.COMPLETED)
            .annotate(start=Min("items__starts_at"))
            .order_by(F("start").desc(nulls_last=True), "-pk")
            .first()
        )
        if visit is None:
            raise ValidationError({"client": [_("This client has no completed visit.")]})
        for decision in visit.return_decisions.filter(is_active=True):
            decision.is_active = False
            decision.save()
        today = timezone.localdate(timezone=ZoneInfo(client.tenant.time_zone))
        return ReturnDecision.objects.create(
            tenant=client.tenant,
            booking=visit,
            hidden_until=today + dt.timedelta(days=POSTPONE_DAYS) if postpone else None,
            reason=reason,
            created_by=membership.user,
        )


@on_removal
def clear_return_decisions(person: Person) -> None:
    clear(ReturnDecision.objects.filter(booking__client__in=person.ids), reason="")
