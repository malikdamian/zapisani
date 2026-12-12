"""Visits seen from the client's side: the card's counters, the quick search, merging (CAL-7)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from bookings.models import Booking, BookingItem, BookingStatus
from clients.models import Client
from core.models import Role

from .conftest import at

pytestmark = pytest.mark.django_db

PAST = dt.date(2026, 1, 5)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def visit(salon, client, start, status=BookingStatus.SCHEDULED, price="120") -> Booking:
    booking = Booking.objects.create(tenant=salon.tenant, client=client, status=status)
    BookingItem.objects.create(
        tenant=salon.tenant,
        booking=booking,
        service=salon.manicure,
        staff_member=salon.ania,
        starts_at=start,
        ends_at=start + dt.timedelta(hours=1),
        duration_minutes=60,
        price=Decimal(price),
        is_active=booking.is_active,
    )
    return booking


def test_the_card_counts_completed_visits_no_shows_and_spend(owner, salon):
    visit(salon, salon.zofia, at(10, date=PAST), BookingStatus.COMPLETED, "120")
    visit(salon, salon.zofia, at(12, date=PAST), BookingStatus.COMPLETED, "80.50")
    visit(salon, salon.zofia, at(14, date=PAST), BookingStatus.NO_SHOW)
    visit(salon, salon.zofia, at(15, date=PAST), BookingStatus.CANCELLED_CLIENT)
    visit(salon, salon.zofia, at(12), BookingStatus.CANCELLED_SALON)
    next_one = visit(salon, salon.zofia, at(16))
    visit(salon, salon.iwona, at(10), BookingStatus.COMPLETED)

    response = owner.get(reverse("booking-summary"), {"client": salon.zofia.pk})

    assert response.status_code == 200
    body = response.json()
    assert (body["completed"], body["no_shows"], body["spent"]) == (2, 1, "200.50")
    assert dt.datetime.fromisoformat(body["next_visit"]) == next_one.items.get().starts_at


def test_a_new_client_has_empty_counters(owner, salon):
    response = owner.get(reverse("booking-summary"), {"client": salon.iwona.pk})

    assert response.json() == {"next_visit": None, "completed": 0, "no_shows": 0, "spent": "0.00"}


def test_the_summary_is_only_for_the_own_business(owner, tenant_b):
    stranger = Client.objects.create(tenant=tenant_b, first_name="Obca")

    response = owner.get(reverse("booking-summary"), {"client": stranger.pk})

    assert response.status_code == 400


def test_quick_search_finds_a_client_by_four_digits_with_her_next_visit(owner, salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.alert = "Uczulenie na lateks"
    salon.zofia.save()
    visit(salon, salon.zofia, at(10, date=PAST), BookingStatus.COMPLETED)
    upcoming = visit(salon, salon.zofia, at(12))
    visit(salon, salon.zofia, at(15), BookingStatus.CANCELLED_CLIENT)

    response = owner.get(reverse("booking-quick-search"), {"q": "4567"})

    assert response.status_code == 200
    [result] = response.json()
    assert result["client"] == {
        "id": salon.zofia.pk,
        "first_name": "Zofia",
        "last_name": "Lis",
        "phone": "+48601234567",
        "alert": "Uczulenie na lateks",
    }
    assert result["next_visit"]["booking"] == upcoming.pk
    assert dt.datetime.fromisoformat(result["next_visit"]["starts_at"]) == at(12)
    assert result["next_visit"]["staff_member"] == salon.ania.pk


def test_quick_search_by_name_leaves_out_archived_and_foreign_clients(owner, salon, tenant_b):
    Client.objects.create(
        tenant=salon.tenant, first_name="Zofia", last_name="Stara", is_archived=True
    )
    Client.objects.create(tenant=tenant_b, first_name="Zofia", last_name="Obca")

    response = owner.get(reverse("booking-quick-search"), {"q": "zof"})

    assert [(r["client"]["first_name"], r["next_visit"]) for r in response.json()] == [
        ("Zofia", None)
    ]
    assert owner.get(reverse("booking-quick-search"), {"q": "z"}).status_code == 400


def test_everyone_may_search_and_read_the_counters(api_client_for, tenant_a, salon):
    viewer = api_client_for(tenant_a, role=Role.STAFF, permissions=[])

    assert viewer.get(reverse("booking-quick-search"), {"q": "zof"}).status_code == 200
    assert viewer.get(reverse("booking-summary"), {"client": salon.zofia.pk}).status_code == 200


def test_merging_clients_moves_their_visits(owner, salon):
    copy = Client.objects.create(tenant=salon.tenant, first_name="Zosia", last_name="Lis")
    moved = visit(salon, copy, at(12))

    response = owner.post(
        reverse("client-merge", kwargs={"pk": salon.zofia.pk}),
        {"other": copy.pk, "take": []},
        format="json",
    )

    assert response.status_code == 200
    moved.refresh_from_db()
    assert (moved.client, moved.version) == (salon.zofia, 2)
    entries = owner.get(reverse("booking-history", kwargs={"pk": moved.pk})).json()
    assert {(c["label"], c["old"], c["new"]) for c in entries[0]["changes"]} == {
        ("Klientka", "Zosia Lis", "Zofia Lis")
    }
