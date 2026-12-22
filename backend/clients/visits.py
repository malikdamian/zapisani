"""A client's last and next visit for lists and the card (UI review B1, #132), and how many
visits she had, to tell two clients with the same name apart (FIX-2)."""

from django.db.models import Count, IntegerField, OuterRef, QuerySet, Subquery
from django.db.models.functions import Coalesce, Greatest, Now

from .models import Client


def with_visit_dates(clients: QuerySet[Client]) -> QuerySet[Client]:
    """``last_visit_at``: the latest completed visit in Zapisani, or the Beautymanago date when
    that is later; ``next_visit_at``: the earliest scheduled or confirmed visit from now;
    ``visit_count``: her completed visits in Zapisani (the import brings no count)."""
    # Bookings depend on clients, so they are imported here, not at the top.
    from bookings.models import Booking, BookingItem, BookingStatus
    from bookings.visits import EDITABLE_STATUSES

    items = BookingItem.objects.filter(booking__client=OuterRef("pk"))
    last = (
        items.filter(booking__status=BookingStatus.COMPLETED)
        .order_by("-starts_at")
        .values("starts_at")[:1]
    )
    upcoming = (
        items.filter(booking__status__in=EDITABLE_STATUSES, starts_at__gte=Now())
        .order_by("starts_at")
        .values("starts_at")[:1]
    )
    completed = (
        Booking.objects.filter(client=OuterRef("pk"), status=BookingStatus.COMPLETED)
        .values("client")
        .annotate(count=Count("pk"))
        .values("count")
    )
    # PostgreSQL's GREATEST skips NULLs, so either date alone is enough.
    return clients.annotate(
        last_visit_at=Greatest(Subquery(last), "legacy_last_visit_at"),
        next_visit_at=Subquery(upcoming),
        visit_count=Coalesce(Subquery(completed, output_field=IntegerField()), 0),
    )
