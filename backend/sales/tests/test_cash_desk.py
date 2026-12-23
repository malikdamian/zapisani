"""Sales in Kasa and Przychody (CHK-3): read-only entries with their sale, and the day close."""

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse

from bookings.models import Booking, BookingStatus
from finance.models import CashDayClose, Expense, ExpenseCategory, Revenue, RevenueSource
from finance.recurring import tenant_today

from .conftest import MONDAY, at, visit

pytestmark = pytest.mark.django_db


def close(client, booking, payments):
    booking.refresh_from_db()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": [{"kind": "service", "booking_item": item.pk} for item in booking.items.all()],
        "payments": payments,
    }
    return client.post(reverse("sale-list"), body, format="json").json()


def test_kasa_shows_sale_entries_with_the_client_and_what_was_sold(reception, salon):
    sale = close(reception, visit(salon), [{"method": "card", "amount": "120.00"}])

    day = reception.get(reverse("cash-desk-day")).json()

    assert day["payments"][0]["sale_info"] == {
        "id": sale["id"],
        "booking": sale["booking"],
        "client": salon.zofia.pk,
        "client_name": "Zofia Lis",
        "performed_on": "2027-03-15",
        "items": ["Manicure hybrydowy"],
        "cash_received": None,
        "cash_change": None,
    }


def test_przychody_shows_the_sale_of_an_entry_and_none_for_manual_ones(owner, salon):
    sale = close(owner, visit(salon), [{"method": "blik", "amount": "120.00"}])
    Revenue.objects.create(
        tenant=salon.tenant,
        date=tenant_today(salon.tenant),
        source=RevenueSource.objects.get(tenant=salon.tenant, name="Szkolenia"),
        gross_amount=Decimal(500),
    )

    rows = owner.get(reverse("revenue-list"), {"is_archived": "false"}).json()

    assert sorted((row["sale_info"] or {}).get("id", 0) for row in rows) == [0, sale["id"]]


def test_the_day_close_counts_cash_from_checkout_and_manual_entries(reception, owner, salon):
    tenant = salon.tenant
    today = tenant_today(tenant)
    CashDayClose.objects.create(
        tenant=tenant,
        date=today - dt.timedelta(days=1),
        opening_cash=Decimal(0),
        expected_cash=Decimal(0),
        counted_cash=Decimal(100),
        left_cash=Decimal(100),
    )
    close(
        reception,
        visit(salon),
        [{"method": "cash", "amount": "50.00"}, {"method": "card", "amount": "70.00"}],
    )
    reception.post(
        reverse("cash-desk-payment-list"),
        {
            "source": RevenueSource.objects.get(tenant=tenant, name="Szkolenia").pk,
            "gross_amount": "30.00",
            "payment_method": "cash",
        },
        format="json",
    )
    Expense.objects.create(
        tenant=tenant,
        date=today,
        gross_amount=Decimal(20),
        category=ExpenseCategory.objects.filter(tenant=tenant, at_cash_desk=True)[0],
        payment_method="cash",
        from_cash_box=True,
    )

    day = reception.get(reverse("cash-desk-day")).json()
    closed = reception.post(
        reverse("cash-day-close-list"),
        {"counted_cash": "160.00", "left_cash": "100.00"},
        format="json",
    )

    assert (day["opening_cash"], day["cash_change"], day["expected_cash"]) == (
        "100.00",
        "60.00",
        "160.00",
    )
    assert [row["payment_method"] for row in day["payment_methods"]] == ["cash", "card"]
    assert closed.status_code == 201, closed.json()
    assert (closed.json()["expected_cash"], closed.json()["difference"]) == ("160.00", "0.00")


def test_kasa_counts_the_visits_of_the_day_that_are_not_checked_out(
    reception, salon, tenant_b, monkeypatch
):
    monkeypatch.setattr("finance.cash_desk_api.tenant_today", lambda tenant: MONDAY)
    monkeypatch.setattr("bookings.visits.timezone", SimpleNamespace(now=lambda: at(17)))
    visit(salon, start=at(0))
    visit(salon, person=salon.ola, start=at(16), status=BookingStatus.SCHEDULED)
    visit(salon, start=at(18))
    visit(salon, start=at(10), status=BookingStatus.COMPLETED)
    visit(salon, start=at(11), status=BookingStatus.NO_SHOW)
    visit(salon, start=at(19), status=BookingStatus.CANCELLED_CLIENT)
    visit(salon, start=at(23, date=MONDAY - dt.timedelta(days=1)))
    visit(salon, start=at(0, date=MONDAY + dt.timedelta(days=1)))
    other = visit(salon, start=at(12))
    Booking.objects.filter(pk=other.pk).update(tenant=tenant_b)

    day = reception.get(reverse("cash-desk-day")).json()

    assert (day["visits_to_close"], day["visits_ahead"]) == (2, 1)


def test_open_visits_do_not_block_closing_the_day(reception, salon, monkeypatch):
    monkeypatch.setattr("finance.cash_desk_api.tenant_today", lambda tenant: MONDAY)
    monkeypatch.setattr("bookings.visits.timezone", SimpleNamespace(now=lambda: at(17)))
    visit(salon, start=at(10))

    closed = reception.post(
        reverse("cash-day-close-list"),
        {"opening_cash": "0.00", "counted_cash": "0.00", "left_cash": "0.00"},
        format="json",
    )

    assert closed.status_code == 201, closed.json()
