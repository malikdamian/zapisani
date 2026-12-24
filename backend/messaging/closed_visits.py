"""What the thank-you and the after-care share: visits closed through checkout."""

import datetime as dt

from django.db.models import Max, Min, QuerySet

from bookings.models import Booking, BookingStatus
from sales.models import Sale

from .models import MessageStatus

# A visit closed later than this after its end (e.g. closing past visits in bulk) gets no message:
# it would come as a surprise.
LATE_CHECKOUT = dt.timedelta(hours=24)
# Sales to look at: the latest time a message is planned is 72 hours after the visit, plus the
# quiet hours.
LOOK_BACK = dt.timedelta(days=4)
# A message that could not go for so long (the app was down) is not sent any more.
TOO_LATE = dt.timedelta(hours=24)
# Messages that went or will go.
GIVEN = (
    MessageStatus.SCHEDULED,
    MessageStatus.SENDING,
    MessageStatus.SENT,
    MessageStatus.DELIVERED,
)


def active_sale(booking: Booking) -> Sale | None:
    return Sale.objects.filter(booking=booking, is_voided=False).first()


def is_closed(booking: Booking) -> bool:
    return booking.status == BookingStatus.COMPLETED and active_sale(booking) is not None


def visit_times(booking: Booking) -> tuple[dt.datetime | None, dt.datetime | None]:
    times = booking.items.aggregate(start=Min("starts_at"), end=Max("ends_at"))
    return times["start"], times["end"]


def closed_sales(now: dt.datetime) -> QuerySet[Sale]:
    """The sales of visits closed lately, with the ``start`` and ``end`` of the visit."""
    return (
        Sale.objects.filter(
            tenant__is_active=True,
            is_voided=False,
            booking__status=BookingStatus.COMPLETED,
            created_at__gte=now - LOOK_BACK,
        )
        .annotate(start=Min("booking__items__starts_at"), end=Max("booking__items__ends_at"))
        .select_related("booking__tenant", "booking__client")
        .order_by("created_at", "pk")
    )
