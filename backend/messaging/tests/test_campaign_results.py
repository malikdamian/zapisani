"""The numbers of a sent campaign (CMP-3, CMP-4)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from bookings.models import Booking, BookingStatus
from bookings.tests.conftest import at
from clients.models import Client
from messaging.models import Campaign, CampaignStatus, Message, MessageKind, MessageStatus
from messaging.templates import messaging_settings

pytestmark = pytest.mark.django_db

LIST = reverse("campaign-list")
# In UTC, so adding days is not changed by the summer time.
SENT = at(12).astimezone(dt.UTC)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def campaign(tenant_a):
    return Campaign.objects.create(
        tenant=tenant_a, name="Laser", status=CampaignStatus.CONFIRMED, estimated_parts=9
    )


@pytest.fixture
def message(tenant_a):
    numbers = iter(range(100, 999))

    def add(campaign, status=MessageStatus.DELIVERED, **fields):
        number = next(numbers)
        phone = f"+48600000{number}"
        client = Client.objects.create(tenant=tenant_a, first_name=f"Anna {number}", phone=phone)
        went = status in (MessageStatus.SENT, MessageStatus.DELIVERED)
        return Message.objects.create(
            tenant=tenant_a,
            client=client,
            campaign=campaign,
            kind=MessageKind.CAMPAIGN,
            channel="sms",
            recipient=phone,
            status=status,
            sent_at=SENT if went else None,
            **fields,
        )

    return add


def booked(message, after, status=BookingStatus.SCHEDULED):
    booking = Booking.objects.create(tenant=message.tenant, client=message.client, status=status)
    Booking.objects.filter(pk=booking.pk).update(created_at=SENT + after)


def results(owner, campaign):
    return owner.get(reverse("campaign-detail", kwargs={"pk": campaign.pk})).json()["results"]


def test_a_draft_has_no_results(owner):
    created = owner.post(LIST, {"name": "Brwi"}, format="json")

    assert created.status_code == 201
    assert created.json()["results"] is None
    assert owner.get(LIST).json()[0]["results"] is None


def test_messages_are_counted_by_what_happened(owner, campaign, message):
    for status in MessageStatus.values:
        message(campaign, status)
    message(campaign, MessageStatus.DELIVERED)

    counted = results(owner, campaign)

    assert counted["recipients"] == 8
    assert (counted["waiting"], counted["sent"], counted["delivered"]) == (2, 3, 2)
    assert (counted["failed"], counted["skipped"], counted["cancelled"]) == (1, 1, 1)


def test_the_cost_is_what_the_provider_charged_or_the_price_in_the_settings(
    owner, campaign, message
):
    settings = messaging_settings(campaign.tenant)
    settings.sms_part_price = Decimal("0.16")
    settings.save()
    message(campaign, parts=2, cost=Decimal("0.2900"))
    message(campaign, parts=2)
    message(campaign, MessageStatus.FAILED, parts=5)

    counted = results(owner, campaign)

    assert (counted["parts"], counted["cost"]) == (4, "0.61")
    assert counted["estimated_cost"] == "1.44"


def test_visits_written_down_within_14_days_count(owner, campaign, message):
    booked(message(campaign), dt.timedelta(minutes=5))
    booked(message(campaign, MessageStatus.SENT), dt.timedelta(days=13, hours=23))
    booked(message(campaign), dt.timedelta(days=14))
    booked(message(campaign), -dt.timedelta(minutes=5))
    message(campaign)

    assert results(owner, campaign)["booked"] == 2


@pytest.mark.parametrize(
    ("status", "counts"),
    [
        (BookingStatus.COMPLETED, 1),
        (BookingStatus.NO_SHOW, 1),
        (BookingStatus.CANCELLED_CLIENT, 0),
        (BookingStatus.CANCELLED_SALON, 0),
        (BookingStatus.DELETED, 0),
    ],
)
def test_cancelled_visits_do_not_count(owner, campaign, message, status, counts):
    booked(message(campaign), dt.timedelta(days=1), status)

    assert results(owner, campaign)["booked"] == counts


def test_two_visits_of_a_client_count_once(owner, campaign, message):
    sent = message(campaign)
    booked(sent, dt.timedelta(days=1))
    booked(sent, dt.timedelta(days=2))

    assert results(owner, campaign)["booked"] == 1


def test_the_newest_campaign_is_first(owner, campaign, message, tenant_a):
    newer = Campaign.objects.create(tenant=tenant_a, name="Brwi")
    message(campaign)

    assert [row["id"] for row in owner.get(LIST).json()] == [newer.pk, campaign.pk]


def test_the_list_needs_as_many_queries_for_many_campaigns(owner, campaign, message, tenant_a):
    message(campaign)
    with CaptureQueriesContext(
        connection,
    ) as one:
        owner.get(LIST)
    for number in range(4):
        other = Campaign.objects.create(
            tenant=tenant_a, name=str(number), status=CampaignStatus.CONFIRMED
        )
        message(other)
    with CaptureQueriesContext(connection) as many:
        assert len(owner.get(LIST).json()) == 5

    assert len(many) == len(one)
