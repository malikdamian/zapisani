"""What came of a campaign (DECISIONS.md "SMS campaigns"), counted from its messages."""

import datetime as dt
from decimal import Decimal

from django.db.models import (
    Case,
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
    When,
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


def visits_after_sms() -> QuerySet[Booking]:
    """Of a message: the client's visits written down within 14 days after the SMS."""
    return Booking.objects.filter(
        client=OuterRef("client"),
        created_at__gte=OuterRef("sent_at"),
        created_at__lt=ExpressionWrapper(
            OuterRef("sent_at") + BOOKED_WITHIN, output_field=Booking._meta.get_field("created_at")
        ),
    ).exclude(status__in=NOT_KEPT)


def booked_after() -> Exists:
    """Of a message: whether the client got a visit after the SMS."""
    return Exists(visits_after_sms())


def messages_with_visits(campaign: Campaign, show: str | None = None) -> QuerySet[Message]:
    """The campaign's messages by the client's name, each with the first visit made after it.
    ``show``: only the "booked" or the "failed" ones."""
    messages = Message.objects.filter(campaign=campaign)
    if show == "booked":
        messages = messages.filter(booked_after(), status__in=WENT)
    elif show == "failed":
        messages = messages.filter(status=MessageStatus.FAILED)
    first = visits_after_sms().order_by("created_at", "pk").values("pk")[:1]
    return (
        messages.select_related("client")
        .annotate(booked_visit=Case(When(status__in=WENT, then=Subquery(first))))
        .order_by("client__last_name", "client__first_name", "pk")
    )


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
