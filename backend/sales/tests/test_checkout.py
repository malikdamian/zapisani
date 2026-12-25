"""Closing a visit (CHK-1): the sale, its revenue entries (ADR 009), voiding and permissions."""

from decimal import Decimal
from typing import Any

import pytest
from django.urls import reverse

from bookings.models import BookingStatus
from core.models import Perm, Role
from finance.models import CashDayClose, Revenue, RevenueKey
from finance.recurring import tenant_today
from sales.models import Sale, SaleItem, SaleItemKind, SaleMethod, SalePayment
from sales.revenue import revenue_parts, split
from staff.models import CommissionRate

from .conftest import PAST_MONDAY, add_item, at, visit

pytestmark = pytest.mark.django_db

SALES = reverse("sale-list")
# 150-250 zł with an en dash, as the API writes ranges.
RANGE = "150,00 zł" + chr(0x2013) + "250,00 zł"


def service_items(booking, **fields) -> list[dict[str, Any]]:
    return [{"kind": "service", "booking_item": item.pk} | fields for item in booking.items.all()]


def checkout(client, booking, items=None, payments=None, **extra):
    booking.refresh_from_db()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": service_items(booking) if items is None else items,
        "payments": [{"method": "card", "amount": "120.00"}] if payments is None else payments,
    } | extra
    return client.post(SALES, body, format="json")


def void(client, sale_id, reason="Pomyłka w kwocie"):
    return client.post(reverse("sale-void", kwargs={"pk": sale_id}), {"reason": reason})


def entries(sale_id) -> list[tuple[str, str, str]]:
    return sorted(
        (entry.source.system_key, entry.payment_method, str(entry.gross_amount))
        for entry in Revenue.objects.filter(sale_id=sale_id, is_archived=False)
    )


# --- Revenue split (ADR 009) -------------------------------------------------------------------


def test_a_payment_is_shared_in_proportion_and_the_cent_goes_to_the_largest_part():
    parts = split(Decimal("100.00"), {"a": Decimal(1), "b": Decimal(1), "c": Decimal(1)})

    assert parts == {"a": Decimal("33.34"), "b": Decimal("33.33"), "c": Decimal("33.33")}
    assert split(Decimal("65.00"), {"t": Decimal(140), "p": Decimal(45)}) == {
        "t": Decimal("49.19"),
        "p": Decimal("15.81"),
    }


def test_voucher_payments_and_free_items_bring_no_revenue():
    items = [
        SaleItem(kind=SaleItemKind.SERVICE, list_price=Decimal(140), price=Decimal(140)),
        SaleItem(
            kind=SaleItemKind.PRODUCT,
            list_price=Decimal(45),
            price=Decimal(45),
            purchase_cost=Decimal(18),
        ),
        SaleItem(kind=SaleItemKind.SERVICE, list_price=Decimal(20), price=Decimal(0)),
    ]
    payments = [
        SalePayment(method=SaleMethod.VOUCHER, amount=Decimal(120)),
        SalePayment(method=SaleMethod.CARD, amount=Decimal(65)),
    ]

    parts = revenue_parts(items, payments)

    assert [(part.source, part.method, part.amount, part.purchase_cost) for part in parts] == [
        (RevenueKey.TREATMENTS, "card", Decimal("49.19"), None),
        (RevenueKey.PRODUCTS, "card", Decimal("15.81"), Decimal(18)),
    ]


# --- Closing a visit ---------------------------------------------------------------------------


def test_closing_a_visit_completes_it_and_writes_its_revenue(owner, salon):
    booking = visit(salon)

    response = checkout(owner, booking, received_by=salon.ola.pk)

    assert response.status_code == 201, response.json()
    body = response.json()
    assert (body["total"], body["date"], body["performed_on"]) == (
        "120.00",
        str(tenant_today(salon.tenant)),
        "2027-03-15",
    )
    assert body["received_by_name"] == "Ola Nowak"
    assert body["items"][0] | {"id": None} == {
        "id": None,
        "position": 0,
        "kind": "service",
        "booking_item": booking.items.get().pk,
        "booking_add_on": None,
        "service": salon.manicure.pk,
        "name": "Manicure hybrydowy",
        "staff_member": salon.ania.pk,
        "staff_member_name": "Ania Kowal",
        "list_price": "120.00",
        "discount": "0.00",
        "price": "120.00",
        "vat_rate": "23",
        "is_free": False,
        "purchase_cost": None,
        "commission_rate": "0.00",
        "commission_amount": "0.00",
        "voucher": None,
        "package": None,
    }
    booking.refresh_from_db()
    assert (booking.status, booking.version) == (BookingStatus.COMPLETED, 2)
    entry = Revenue.objects.get(sale_id=body["id"])
    assert (entry.source.name, entry.payment_method, entry.gross_amount) == (
        "Zabiegi",
        "card",
        Decimal("120.00"),
    )
    assert (entry.date, entry.staff_member, entry.created_by) == (
        tenant_today(salon.tenant),
        salon.ola,
        owner.user,
    )


def test_closed_visit_money_shows_in_revenue_and_in_todays_cash_desk(owner, salon):
    sale = checkout(
        owner,
        visit(salon),
        payments=[{"method": "cash", "amount": "120.00", "cash_received": "200.00"}],
    ).json()

    revenue = owner.get(reverse("revenue-list"), {"is_archived": "false"}).json()
    day = owner.get(reverse("cash-desk-day")).json()

    assert [(row["gross_amount"], row["sale"]) for row in revenue] == [("120.00", sale["id"])]
    assert [(row["gross_amount"], row["sale"]) for row in day["payments"]] == [
        ("120.00", sale["id"])
    ]
    assert day["cash_change"] == "120.00"
    assert sale["payments"][0]["change"] == "80.00"
    cash = day["payments"][0]["sale_info"]
    assert (cash["cash_received"], cash["cash_change"]) == ("200.00", "80.00")
    panel = owner.get(reverse("booking-detail", args=[sale["booking"]])).json()["sale"]
    assert panel["payments"] == [
        {
            "method": "cash",
            "amount": "120.00",
            "cash_received": "200.00",
            "change": "80.00",
            "package": None,
        }
    ]


def test_a_discount_and_a_split_payment_give_one_entry_per_method(owner, salon):
    booking = visit(salon)

    response = checkout(
        owner,
        booking,
        items=service_items(booking, discount="12.00"),
        payments=[
            {"method": "cash", "amount": "50.00", "cash_received": "100.00"},
            {"method": "card", "amount": "58.00"},
        ],
    )

    assert response.status_code == 201, response.json()
    assert response.json()["total"] == "108.00"
    assert entries(response.json()["id"]) == [
        ("treatments", "card", "58.00"),
        ("treatments", "cash", "50.00"),
    ]
    rows = owner.get(reverse("cash-desk-day")).json()["payments"]
    assert {(row["payment_method"], row["sale_info"]["cash_change"]) for row in rows} == {
        ("card", "50.00"),
        ("cash", "50.00"),
    }


def test_entries_add_up_to_the_payments_of_each_method(owner, salon):
    booking = visit(salon)
    add_item(salon, booking, salon.consultation, salon.ania, at(11), "33.33")
    items = [
        *service_items(booking),
        {"kind": "product", "name": "Oliwka", "list_price": "45.01", "purchase_cost": "18.00"},
    ]

    response = checkout(
        owner,
        booking,
        items=items,
        payments=[
            {"method": "blik", "amount": "100.00"},
            {"method": "transfer", "amount": "98.34"},
        ],
    )

    assert response.status_code == 201, response.json()
    sale_id = response.json()["id"]
    by_method: dict[str, Decimal] = {}
    for entry in Revenue.objects.filter(sale_id=sale_id):
        by_method[entry.payment_method] = by_method.get(entry.payment_method, Decimal(0)) + (
            entry.gross_amount
        )
    assert by_method == {"blik": Decimal("100.00"), "transfer": Decimal("98.34")}
    products = Revenue.objects.filter(sale_id=sale_id, source__system_key=RevenueKey.PRODUCTS)
    assert sum((entry.purchase_cost or Decimal(0) for entry in products), Decimal(0)) == Decimal(18)


def test_a_free_item_costs_nothing_and_brings_no_revenue(owner, salon):
    booking = visit(salon)
    add_item(salon, booking, salon.consultation, salon.ania, at(11), "40")
    items = service_items(booking)
    items[1]["is_free"] = True

    body = checkout(owner, booking, items=items).json()

    assert (body["total"], body["items"][1]["price"], body["items"][1]["discount"]) == (
        "120.00",
        "0.00",
        "40.00",
    )
    assert entries(body["id"]) == [("treatments", "card", "120.00")]


def test_a_sale_of_free_items_only_needs_no_payment(owner, salon):
    booking = visit(salon)

    response = checkout(owner, booking, items=service_items(booking, is_free=True), payments=[])

    assert response.status_code == 201
    assert Revenue.objects.filter(sale_id=response.json()["id"]).count() == 0


# --- Prices and payments -----------------------------------------------------------------------


def test_a_price_range_needs_the_final_price_and_any_price_is_allowed(owner, salon):
    booking = visit(salon, price="150", price_max="250")

    missing = checkout(owner, booking)
    outside = checkout(
        owner,
        booking,
        items=service_items(booking, list_price="300.00"),
        payments=[{"method": "card", "amount": "300.00"}],
    )

    assert missing.json() == {
        "items": [f"Wpisz cenę końcową usługi Manicure hybrydowy: cennik podaje {RANGE}."]
    }
    assert outside.status_code == 201


@pytest.mark.parametrize(
    ("list_price", "discount", "paid"),
    [
        ("200.00", "0.00", "200.00"),
        ("200.00", "20.00", "180.00"),
        ("90.00", "0.00", "90.00"),
        ("90.00", "9.00", "81.00"),
    ],
    ids=["higher", "higher-discount", "lower", "lower-discount"],
)
def test_a_fixed_price_can_be_changed_and_counts_everywhere(
    owner, salon, list_price, discount, paid
):
    CommissionRate.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, rate=Decimal(50), valid_from=PAST_MONDAY
    )
    booking = visit(salon)

    response = checkout(
        owner,
        booking,
        items=service_items(booking, list_price=list_price, discount=discount),
        payments=[{"method": "card", "amount": paid}],
    )

    assert response.status_code == 201, response.json()
    item = response.json()["items"][0]
    assert (item["list_price"], item["price"], response.json()["total"]) == (
        list_price,
        paid,
        paid,
    )
    assert item["commission_amount"] == str((Decimal(paid) / 2).quantize(Decimal("0.01")))
    assert entries(response.json()["id"]) == [(RevenueKey.TREATMENTS, "card", paid)]


def test_every_visit_service_must_be_there(owner, salon):
    booking = visit(salon)
    add_item(salon, booking, salon.consultation, salon.ola, at(11), "0")
    first = service_items(booking)[:1]

    missing = checkout(owner, booking, items=first)

    assert missing.json()["items"] == [
        "W rozliczeniu muszą być wszystkie usługi wizyty (jeśli nic nie kosztuje, zaznacz "
        "gratis): Konsultacja."
    ]


@pytest.mark.parametrize(
    "payments, message",
    [
        ([], "Wybierz, jak klientka płaci."),
        (
            [{"method": "card", "amount": "100.00"}],
            "Płatności dają razem 100,00 zł, a do zapłaty jest 120,00 zł.",
        ),
        (
            [{"method": "card", "amount": "60.00"}, {"method": "card", "amount": "60.00"}],
            "Wybierz dwie różne formy płatności.",
        ),
        (
            [{"method": "card", "amount": "120.00", "cash_received": "200.00"}],
            "Otrzymaną gotówkę można podać tylko przy płatności gotówką.",
        ),
        (
            [{"method": "cash", "amount": "120.00", "cash_received": "100.00"}],
            "Otrzymano mniej gotówki, niż jest do zapłaty.",
        ),
    ],
)
def test_payments_must_cover_the_total(owner, salon, payments, message):
    booking = visit(salon)

    response = checkout(owner, booking, payments=payments)

    assert response.status_code == 400
    assert response.json() == {"payments": [message]}
    booking.refresh_from_db()
    assert booking.status == BookingStatus.CONFIRMED


def test_a_sale_is_paid_with_at_most_two_methods(owner, salon):
    payments = [
        {"method": "card", "amount": "40.00"},
        {"method": "cash", "amount": "40.00"},
        {"method": "blik", "amount": "40.00"},
    ]

    response = checkout(owner, visit(salon), payments=payments)

    assert response.json() == {"payments": ["Sprzedaż można opłacić najwyżej dwiema formami."]}


# --- Commission --------------------------------------------------------------------------------


def test_commission_is_stored_from_the_rate_valid_on_the_visit_day(owner, salon):
    CommissionRate.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, rate=Decimal(30), valid_from=PAST_MONDAY
    )
    CommissionRate.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ania,
        rate=Decimal(40),
        valid_from=PAST_MONDAY.replace(year=2028),
    )
    booking = visit(salon)

    body = checkout(
        owner,
        booking,
        items=service_items(booking, discount="12.00"),
        payments=[{"method": "card", "amount": "108.00"}],
    ).json()

    assert (body["items"][0]["commission_rate"], body["items"][0]["commission_amount"]) == (
        "30.00",
        "32.40",
    )


def test_free_items_earn_commission_only_with_the_setting(owner, salon):
    CommissionRate.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, rate=Decimal(30), valid_from=PAST_MONDAY
    )
    first, second = visit(salon), visit(salon, start=at(12))

    without = checkout(owner, first, items=service_items(first, is_free=True), payments=[]).json()
    owner.patch(reverse("sale-sales-settings"), {"free_items_earn_commission": True})
    with_setting = checkout(owner, second, items=service_items(second, is_free=True), payments=[])

    assert without["items"][0]["commission_amount"] == "0.00"
    assert with_setting.json()["items"][0]["commission_amount"] == "36.00"


def test_commission_is_hidden_without_view_all_earnings(reception, salon):
    body = checkout(reception, visit(salon)).json()

    assert body["items"][0]["commission_rate"] is None
    assert SaleItem.objects.get(pk=body["items"][0]["id"]).commission_rate == Decimal(0)


# --- Who may close -----------------------------------------------------------------------------


def test_staff_close_their_own_visits_also_after_they_happened(staff_ania, salon):
    past = visit(salon, start=at(10, date=PAST_MONDAY))

    assert checkout(staff_ania, past).status_code == 201


def test_staff_cannot_close_other_peoples_visits(staff_ania, salon):
    booking = visit(salon, person=salon.ola)

    response = checkout(staff_ania, booking)
    draft = staff_ania.get(reverse("sale-draft"), {"booking": booking.pk})

    assert response.status_code == 403
    assert response.json() == {"detail": "Możesz rozliczać tylko swoje wizyty."}
    assert draft.status_code == 403


def test_reception_closes_everyones_visits(reception, salon):
    assert checkout(reception, visit(salon, person=salon.ola)).status_code == 201


def test_closing_needs_cash_desk(api_client_for, tenant_a, salon):
    client = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_ALL_BOOKINGS])

    assert checkout(client, visit(salon)).status_code == 403


def test_a_changed_visit_gives_409_with_the_current_visit(owner, salon):
    booking = visit(salon)
    body = {
        "booking": booking.pk,
        "version": booking.version + 1,
        "items": service_items(booking),
        "payments": [{"method": "card", "amount": "120.00"}],
    }

    response = owner.post(SALES, body, format="json")

    assert response.status_code == 409
    assert response.json()["version"] == booking.version
    assert Sale.objects.count() == 0


def test_only_planned_visits_can_be_closed(owner, salon):
    booking = visit(salon, status=BookingStatus.NO_SHOW)

    response = checkout(owner, booking)

    assert response.json() == {
        "booking": ["Rozliczyć można tylko wizytę zaplanowaną albo potwierdzoną."]
    }


def test_a_closed_cash_day_refuses_sales(owner, salon):
    CashDayClose.objects.create(
        tenant=salon.tenant,
        date=tenant_today(salon.tenant),
        opening_cash=Decimal(0),
        expected_cash=Decimal(0),
        counted_cash=Decimal(0),
    )

    response = checkout(owner, visit(salon))

    assert response.json() == {
        "date": [
            "Ten dzień jest zamknięty w Kasie. Otwórz go ponownie, aby zmienić jego pieniądze."
        ]
    }


# --- Status changes ----------------------------------------------------------------------------


def test_a_visit_is_completed_only_through_checkout(owner, salon):
    booking = visit(salon)
    url = reverse("booking-set-status", kwargs={"pk": booking.pk})

    response = owner.post(url, {"version": booking.version, "status": "completed"})

    assert response.json() == {"status": ["Wizytę kończy się, rozliczając ją (Rozlicz)."]}


def test_a_closed_visit_changes_status_only_after_voiding_its_sale(owner, salon):
    booking = visit(salon)
    sale = checkout(owner, booking).json()
    booking.refresh_from_db()
    url = reverse("booking-set-status", kwargs={"pk": booking.pk})

    refused = owner.post(url, {"version": booking.version, "status": "no_show"})
    void(owner, sale["id"])
    booking.refresh_from_db()
    allowed = owner.post(url, {"version": booking.version, "status": "no_show"})

    assert refused.json() == {
        "status": ["Najpierw popraw rozliczenie: unieważnienie go otwiera wizytę ponownie."]
    }
    assert allowed.status_code == 200


# --- Voiding -----------------------------------------------------------------------------------


def test_voiding_archives_the_revenue_and_reopens_the_visit(owner, salon):
    booking = visit(salon)
    sale = checkout(owner, booking).json()

    response = void(owner, sale["id"])

    assert response.status_code == 200
    assert (response.json()["is_voided"], response.json()["void_reason"]) == (
        True,
        "Pomyłka w kwocie",
    )
    assert entries(sale["id"]) == []
    booking.refresh_from_db()
    assert booking.status == BookingStatus.CONFIRMED
    assert checkout(owner, booking).status_code == 201
    assert void(owner, sale["id"]).json() == {"sale": ["Ta sprzedaż jest już unieważniona."]}


def test_voiding_needs_correct_bookings_and_a_reason(reception, owner, salon):
    sale = checkout(owner, visit(salon)).json()

    assert void(reception, sale["id"]).status_code == 403
    assert void(owner, sale["id"], reason="").status_code == 400


def test_a_sale_of_a_closed_day_cannot_be_voided(owner, salon):
    sale = checkout(owner, visit(salon)).json()
    CashDayClose.objects.create(
        tenant=salon.tenant,
        date=tenant_today(salon.tenant),
        opening_cash=Decimal(0),
        expected_cash=Decimal(0),
        counted_cash=Decimal(0),
    )

    assert void(owner, sale["id"]).status_code == 400
    assert entries(sale["id"]) == [("treatments", "card", "120.00")]


# --- Entries are read-only in Finance ----------------------------------------------------------


def test_sale_entries_cannot_be_changed_in_finance_or_at_the_cash_desk(owner, salon):
    sale = checkout(owner, visit(salon)).json()
    entry = Revenue.objects.get(sale_id=sale["id"])
    message = {"non_field_errors": ["Ten wpis pochodzi z rozliczenia. Popraw rozliczenie."]}

    in_finance = owner.patch(
        reverse("revenue-detail", kwargs={"pk": entry.pk}), {"is_archived": True}, format="json"
    )
    at_cash_desk = owner.patch(
        reverse("cash-desk-payment-detail", kwargs={"pk": entry.pk}),
        {"gross_amount": "1.00"},
        format="json",
    )

    assert (in_finance.status_code, in_finance.json()) == (400, message)
    assert (at_cash_desk.status_code, at_cash_desk.json()) == (400, message)


# --- Front-desk sales, lists, draft and settings ----------------------------------------------


def test_a_front_desk_sale_has_no_visit(reception, salon):
    body = {
        "client": salon.iwona.pk,
        "items": [
            {"kind": "product", "name": "Krem do rąk", "list_price": "45.00", "purchase_cost": "20"}
        ],
        "payments": [{"method": "blik", "amount": "45.00"}],
    }

    response = reception.post(SALES, body, format="json")

    assert response.status_code == 201, response.json()
    sale = Sale.objects.get(pk=response.json()["id"])
    assert (sale.booking, sale.client, sale.performed_on) == (None, salon.iwona, sale.date)
    entry = Revenue.objects.get(sale=sale)
    assert (entry.source.system_key, entry.gross_amount, entry.purchase_cost) == (
        RevenueKey.PRODUCTS,
        Decimal("45.00"),
        Decimal("20.00"),
    )


def test_the_cash_desk_sees_only_todays_sales(reception, owner, salon):
    today = checkout(owner, visit(salon)).json()
    older = checkout(owner, visit(salon, start=at(12))).json()
    Sale.objects.filter(pk=older["id"]).update(date=PAST_MONDAY)

    seen = [row["id"] for row in reception.get(SALES).json()]
    everything = [row["id"] for row in owner.get(SALES).json()]

    assert seen == [today["id"]]
    assert sorted(everything) == sorted([today["id"], older["id"]])
    assert reception.get(reverse("sale-detail", kwargs={"pk": older["id"]})).status_code == 404


def test_the_draft_has_the_visit_services_and_the_client_discounts(owner, salon):
    salon.zofia.service_discount_pct = Decimal(10)
    salon.zofia.save()
    booking = visit(salon, price="150", price_max="250")

    body = owner.get(reverse("sale-draft"), {"booking": booking.pk}).json()

    assert body["service_discount_pct"] == "10.00"
    assert body["client"]["first_name"] == "Zofia"
    assert body["items"] == [
        {
            "booking_item": booking.items.get().pk,
            "service": salon.manicure.pk,
            "name": "Manicure hybrydowy",
            "staff_member": salon.ania.pk,
            "staff_member_name": "Ania Kowal",
            "price": "150.00",
            "price_max": "250.00",
            "catalog_price": "120.00",
            "catalog_price_max": None,
            "vat_rate": "23",
            "add_ons": [],
        }
    ]


def test_settings_are_read_by_everyone_and_changed_with_manage_settings(staff_ania, owner, salon):
    url = reverse("sale-sales-settings")

    assert staff_ania.get(url).json() == {
        "voucher_validity_months": 12,
        "bulk_payment_method": "card",
        "free_items_earn_commission": False,
    }
    assert staff_ania.patch(url, {"voucher_validity_months": 6}).status_code == 403
    assert owner.patch(url, {"voucher_validity_months": 6}).json()["voucher_validity_months"] == 6


def test_a_sold_item_keeps_its_vat_rate_when_the_services_change(owner, salon):
    sale = checkout(owner, visit(salon)).json()

    changed = owner.post(
        reverse("service-bulk"), {"ids": [salon.manicure.pk], "vat_rate": "8"}, format="json"
    )

    assert changed.status_code == 204
    salon.manicure.refresh_from_db()
    assert salon.manicure.vat_rate == "8"
    assert SaleItem.objects.get(sale_id=sale["id"]).vat_rate == "23"


def test_the_visit_shows_its_checkout(owner, salon):
    booking = visit(salon)
    sale = checkout(owner, booking, received_by=salon.ola.pk).json()

    body = owner.get(reverse("booking-detail", kwargs={"pk": booking.pk})).json()

    assert body["sale"] == {
        "id": sale["id"],
        "date": sale["date"],
        "total": "120.00",
        "received_by_name": "Ola Nowak",
        "payments": [
            {
                "method": "card",
                "amount": "120.00",
                "cash_received": None,
                "change": None,
                "package": None,
            }
        ],
        "items": [{"booking_item": booking.items.get().pk, "price": "120.00"}],
        "add_ons": [],
    }


def test_the_client_card_spend_counts_sales_that_are_not_voided(owner, salon):
    kept = checkout(owner, visit(salon)).json()
    voided = checkout(owner, visit(salon, start=at(12))).json()
    void(owner, voided["id"])

    body = owner.get(reverse("booking-summary"), {"client": salon.zofia.pk}).json()

    assert kept["total"] == "120.00"
    assert (body["completed"], body["spent"]) == (1, "120.00")


def test_a_closed_visit_shows_the_prices_charged_for_its_services(owner, salon):
    booking = visit(salon, price="180", price_max="220")
    item = booking.items.get()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": [
            {"kind": "service", "booking_item": item.pk, "list_price": "210", "discount": "10"},
            {"kind": "product", "name": "Krem do rąk", "list_price": "45.00"},
        ],
        "payments": [{"method": "card", "amount": "245.00"}],
    }

    assert owner.post(SALES, body, format="json").status_code == 201
    url = reverse("booking-detail", kwargs={"pk": booking.pk})
    sale = owner.get(url).json()["sale"]

    assert sale["total"] == "245.00"
    assert sale["items"] == [{"booking_item": item.pk, "price": "200.00"}]
