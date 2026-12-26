"""The clients' door to the calendar (ADR 016): the same rules as for staff, without exceptions.

Nothing here takes a membership or accepts a warning, and a refusal is only a code: texts written
for staff name people and their hours.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from core.history import changes_by_client
from core.models import Tenant

from .models import Booking, BookingSource, BookingStatus, CancelReason
from .rules import Refusal
from .visits import VisitData, VisitRefused, refuse_problems, save_new_visit, save_status


class OnlineRefused(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.value)
        self.refusal = refusal


@contextmanager
def _without_details() -> Iterator[None]:
    try:
        yield
    except VisitRefused as refused:
        # Without the cause, or the staff text would go to the logs with the traceback.
        raise OnlineRefused(refused.refusal) from None


def book_online(tenant: Tenant, data: VisitData) -> Booking:
    if any(request.starts_at <= timezone.now() for request in data.items):
        raise OnlineRefused(Refusal.UNAVAILABLE)
    data.source = BookingSource.ONLINE
    with _without_details(), changes_by_client():
        return save_new_visit(tenant, data, None, refuse_problems)


def cancel_online(booking: Booking) -> Booking:
    """Cancels a planned visit that has not started. A second click changes nothing."""

    def check(booking: Booking, correction: bool) -> None:
        started = booking.items.filter(starts_at__lte=timezone.now()).exists()
        if correction or started:
            raise OnlineRefused(Refusal.CLOSED)

    with _without_details(), changes_by_client(), transaction.atomic():
        booking, changed = save_status(
            booking,
            None,
            BookingStatus.CANCELLED_CLIENT,
            check,
            user=None,
            reason=CancelReason.CLIENT,
        )
        if changed:
            booking.is_online_news = True
            Booking.objects.filter(pk=booking.pk).update(is_online_news=True)
    return booking


def online_news(tenant: Tenant) -> QuerySet[Booking]:
    """ "Nowe z internetu": what clients booked or cancelled and nobody has opened. A visit the
    salon has closed, or cancelled itself, is no news any more."""
    return Booking.objects.for_tenant(tenant).filter(
        is_online_news=True,
        status__in=[
            BookingStatus.SCHEDULED,
            BookingStatus.CONFIRMED,
            BookingStatus.CANCELLED_CLIENT,
        ],
    )


def mark_seen(tenant: Tenant, versions: Iterable[tuple[int, int]]) -> None:
    """``versions``: ids of visits with the version that was seen. A visit the client cancelled
    in the meantime stays on the list."""
    seen = Q()
    for pk, version in versions:
        seen |= Q(pk=pk, version=version)
    if seen:
        # Who opened a visit is not kept (DECISIONS.md), so there is no history entry. The new
        # ``updated_at`` takes the visit off the list on the other devices (ADR 008).
        Booking.objects.for_tenant(tenant).filter(seen, is_online_news=True).update(
            is_online_news=False, updated_at=timezone.now()
        )
