"""What came of a campaign (DECISIONS.md "SMS campaigns"), counted from its messages."""

import datetime as dt
from decimal import Decimal

from django.db.models import (
    Count,
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
)
from django.db.models.functions import Coalesce

from bookings.models import Booking, BookingStatus

from .models import Campaign, Message, MessageStatus, MessagingSettings

WAITING = (MessageStatus.SCHEDULED, MessageStatus.SENDING)
WENT = (MessageStatus.SENT, MessageStatus.DELIVERED)
# A visit made this long after the SMS counts as booked afterwards.
BOOKED_WITHIN = dt.timedelta(days=14)
NOT_KEPT = (
    BookingStatus.CANCELLED_CLIENT,
    BookingStatus.CANCELLED_SALON,
    BookingStatus.DELETED,
)
MONEY = DecimalField(max_digits=14, decimal_places=4)


def booked_after() -> Exists:
    """Of a message: whether its client got a visit written down within 14 days after the SMS."""
    visits = Booking.objects.filter(
        client=OuterRef("client"),
        created_at__gte=OuterRef("sent_at"),
        created_at__lt=ExpressionWrapper(
            OuterRef("sent_at") + BOOKED_WITHIN, output_field=Booking._meta.get_field("created_at")
        ),
    ).exclude(status__in=NOT_KEPT)
    return Exists(visits)


def with_results(campaigns: QuerySet[Campaign]) -> QuerySet[Campaign]:
    """Adds the numbers to each campaign, in one query for the whole list."""
    price = MessagingSettings.objects.filter(tenant=OuterRef("tenant")).values("sms_part_price")
    booked = (
        Message.objects.filter(booked_after(), campaign=OuterRef("pk"), status__in=WENT)
        .order_by()
        .values("campaign")
        .annotate(number=Count("pk"))
        .values("number")
    )
    went = Q(messages__status__in=WENT)

    def number(*statuses: str) -> Count:
        return Count("messages", filter=Q(messages__status__in=statuses))

    return campaigns.annotate(sms_price=Subquery(price[:1], output_field=MONEY)).annotate(
        recipients_number=Count("messages"),
        waiting_number=number(*WAITING),
        sent_number=number(*WENT),
        delivered_number=number(MessageStatus.DELIVERED),
        failed_number=number(MessageStatus.FAILED),
        skipped_number=number(MessageStatus.SKIPPED),
        cancelled_number=number(MessageStatus.CANCELLED),
        booked_number=Coalesce(Subquery(booked), 0),
        sent_parts=Coalesce(Sum(Coalesce("messages__parts", 1), filter=went), 0),
        # What SMSAPI charged; a message without its price costs what the settings say.
        real_cost=Coalesce(
            Sum(
                Coalesce(
                    "messages__cost",
                    ExpressionWrapper(
                        Coalesce(F("messages__parts"), 1) * F("sms_price"), output_field=MONEY
                    ),
                ),
                filter=went,
                output_field=MONEY,
            ),
            Decimal(0),
            output_field=MONEY,
        ),
    )
