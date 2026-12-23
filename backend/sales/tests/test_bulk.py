"""Do rozliczenia (CHK-4): the list of past open visits, closing them in bulk and no-shows."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from bookings.models import BookingStatus
from core.models import Perm, Role
from finance.models import CashDayClose, Revenue
from sales.models import Sale

from .conftest import PAST_MONDAY, at, visit

pytestmark = pytest.mark.django_db

TO_CLOSE = reverse("sale-to-close")
TUESDAY = PAST_MONDAY + dt.timedelta(days=1)
# The API writes ranges with an en dash.
RANGE = "150,00 zł" + chr(0x2013) + "250,00 zł."


def bulk(client, name, visits):
    body = {"visits": visits}
    return client.post(reverse(f"sale-{name}"), body, format="json")


def entry(booking, **fields):
    booking.refresh_from_db()
    return {"booking": booking.pk, "version": booking.version} | fields


def test_the_list_has_past_open_visits_oldest_first(reception, salon):
    tuesday = visit(salon, start=at(10, date=TUESDAY))
    monday = visit(salon, start=at(12, date=PAST_MONDAY), status=BookingStatus.SCHEDULED)
    visit(salon, start=at(10))
    visit(salon, start=at(14, date=PAST_MONDAY), status=BookingStatus.NO_SHOW)
    visit(salon, start=at(15, date=PAST_MONDAY), status=BookingStatus.CANCELLED_CLIENT)

    rows = reception.get(TO_CLOSE).json()

    assert [row["id"] for row in rows] == [monday.pk, tuesday.pk]
    assert rows[0]["items"][0]["price"] == "120.00"


def test_the_list_filters_by_person_and_days(reception, salon):
    ania = visit(salon, start=at(10, date=PAST_MONDAY))
    ola = visit(salon, person=salon.ola, start=at(10, date=TUESDAY))

    by_person = reception.get(TO_CLOSE, {"staff_member": salon.ola.pk}).json()
    by_day = reception.get(TO_CLOSE, {"date_before": str(PAST_MONDAY)}).json()
    later = reception.get(TO_CLOSE, {"date_after": str(TUESDAY)}).json()

    assert [row["id"] for row in by_person] == [ola.pk]
    assert [row["id"] for row in by_day] == [ania.pk]
    assert [row["id"] for row in later] == [ola.pk]


def test_staff_see_only_their_own_visits(staff_ania, salon):
    own = visit(salon, start=at(10, date=PAST_MONDAY))
    visit(salon, person=salon.ola, start=at(11, date=PAST_MONDAY))

    assert [row["id"] for row in staff_ania.get(TO_CLOSE).json()] == [own.pk]


def test_closing_in_bulk_makes_one_sale_per_visit_on_the_visit_day(reception, salon):
    first = visit(salon, start=at(10, date=PAST_MONDAY))
    ranged = visit(salon, start=at(10, date=TUESDAY), price="150", price_max="250")
    price = {"booking_item": ranged.items.get().pk, "list_price": "200.00"}

    response = bulk(
        reception,
        "bulk-close",
        [entry(first), entry(ranged, method="cash", prices=[price])],
    )

    assert response.status_code == 200, response.json()
    assert response.json() == {"count": 2, "with_package": []}
    sales = {sale.booking_id: sale for sale in Sale.objects.all()}
    assert (sales[first.pk].date, sales[first.pk].total) == (PAST_MONDAY, Decimal(120))
    assert (sales[ranged.pk].date, sales[ranged.pk].total) == (TUESDAY, Decimal(200))
    cash = Revenue.objects.get(sale=sales[ranged.pk])
    assert (cash.date, cash.payment_method, cash.gross_amount) == (TUESDAY, "cash", Decimal(200))
    first.refresh_from_db()
    assert first.status == BookingStatus.COMPLETED


def test_bulk_closing_saves_all_or_nothing_and_lists_the_problems(reception, salon):
    fine = visit(salon, start=at(10, date=PAST_MONDAY))
    ranged = visit(salon, start=at(11, date=PAST_MONDAY), price="150", price_max="250")
    stale = visit(salon, start=at(12, date=PAST_MONDAY))
    old = entry(stale)
    stale.version += 1
    stale.save()

    response = bulk(reception, "bulk-close", [entry(fine), entry(ranged), old])

    assert response.status_code == 400
    assert response.json() == {
        "visits": [
            {
                "booking": ranged.pk,
                "messages": [
                    "Wpisz cenę końcową usługi Manicure hybrydowy: cennik podaje " + RANGE
                ],
            },
            {
                "booking": stale.pk,
                "messages": ["Wizyta zmieniła się w międzyczasie. Odśwież listę."],
            },
        ]
    }
    assert Sale.objects.count() == 0
    fine.refresh_from_db()
    assert fine.status == BookingStatus.CONFIRMED


def test_a_visit_on_a_closed_cash_day_is_not_closed(reception, salon):
    booking = visit(salon, start=at(10, date=PAST_MONDAY))
    CashDayClose.objects.create(
        tenant=salon.tenant,
        date=PAST_MONDAY,
        opening_cash=Decimal(0),
        expected_cash=Decimal(0),
        counted_cash=Decimal(0),
    )

    response = bulk(reception, "bulk-close", [entry(booking)])

    assert response.json()["visits"][0]["messages"] == [
        "Ten dzień jest zamknięty w Kasie. Otwórz go ponownie, aby zmienić jego pieniądze."
    ]


def test_marking_no_shows_in_bulk(reception, salon):
    first = visit(salon, start=at(10, date=PAST_MONDAY))
    second = visit(salon, start=at(11, date=PAST_MONDAY), status=BookingStatus.SCHEDULED)

    response = bulk(reception, "bulk-no-show", [entry(first), entry(second)])

    assert response.json() == {"count": 2, "with_package": []}
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.status, second.status) == (BookingStatus.NO_SHOW, BookingStatus.NO_SHOW)


def test_bulk_actions_need_the_cash_desk(api_client_for, tenant_a, salon):
    client = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_ALL_BOOKINGS])
    booking = visit(salon, start=at(10, date=PAST_MONDAY))

    assert client.get(TO_CLOSE).status_code == 403
    assert bulk(client, "bulk-close", [entry(booking)]).status_code == 403
    assert bulk(client, "bulk-no-show", [entry(booking)]).status_code == 403
