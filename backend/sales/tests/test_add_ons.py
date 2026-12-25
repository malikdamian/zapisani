"""Add-ons in the money (ADD-4, ADR 015): checkout, bulk closing, Kasa, pay and reports."""

import datetime as dt
import io
from decimal import Decimal
from typing import Any

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from bookings.clients import last_services
from bookings.models import BookingItemAddOn
from core.models import Perm, Role
from finance.models import Revenue
from sales.clients import client_spend
from sales.models import Sale, SaleItem, Voucher
from services.models import AddOn
from staff.commission import set_rate

from .conftest import PAST_MONDAY, add_item, at, link, visit
from .test_packages import make_package

pytestmark = pytest.mark.django_db

SALES = reverse("sale-list")
NOVEMBER = {"period": "month", "date": "2026-11-15"}


def make_add_on(service, name, price, **fields) -> AddOn:
    add_on = AddOn.objects.create(
        tenant=service.tenant, name=name, price=Decimal(price), extra_minutes=10, **fields
    )
    add_on.services.add(service)
    return add_on


def with_add_on(booking, add_on, price=None) -> BookingItemAddOn:
    return BookingItemAddOn.objects.create(
        tenant=booking.tenant,
        booking_item=booking.items.order_by("position")[0],
        add_on=add_on,
        name=add_on.name,
        price=add_on.price if price is None else Decimal(price),
        extra_minutes=10,
    )


@pytest.fixture
def lamp(salon) -> AddOn:
    return make_add_on(salon.manicure, "Lampa LED", "50", vat_rate="8")


@pytest.fixture
def pattern(salon) -> AddOn:
    return make_add_on(salon.manicure, "Zdobienie", "20")


@pytest.fixture
def booking(salon, lamp):
    """A visit of 2 November: a manicure for 120 zł with the lamp for 50 zł."""
    set_rate(salon.tenant, salon.ania, Decimal(30), dt.date(2026, 1, 1))
    booking = visit(salon, start=at(10, date=PAST_MONDAY))
    with_add_on(booking, lamp)
    return booking


def items_of(booking, **fields) -> list[dict[str, Any]]:
    """What the checkout sends: each service and its add-ons; ``fields`` go to the add-ons."""
    items: list[dict[str, Any]] = []
    for item in booking.items.order_by("position"):
        items.append({"kind": "service", "booking_item": item.pk})
        items += [
            {"kind": "addon", "booking_add_on": add_on.pk} | fields for add_on in item.add_ons.all()
        ]
    return items


def post(api, booking, items=None, payments=(), **extra):
    booking.refresh_from_db()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": items_of(booking) if items is None else items,
        "payments": list(payments),
    } | extra
    return api.post(SALES, body, format="json")


def close(api, booking, items=None, payments=(), **extra) -> dict[str, Any]:
    response = post(api, booking, items, payments, **extra)
    assert response.status_code == 201, response.json()
    body: dict[str, Any] = response.json()
    return body


def pay(method, amount, **fields) -> dict[str, Any]:
    return {"method": method, "amount": amount} | fields


def revenue(sale) -> dict[tuple[str, str], Decimal]:
    rows = Revenue.objects.filter(sale_id=sale["id"], is_archived=False)
    return {(row.source.system_key, row.payment_method): row.gross_amount for row in rows}


def november(owner, person) -> dict[str, Any]:
    """The takings of the month as pay and the reports count them."""
    owner.get(reverse("payroll-month-for-month"), {"month": "2026-11-01"})
    month = owner.get(reverse("payroll-month-for-month"), {"month": "2026-11-01"}).json()
    entry = next(row for row in month["entries"] if row["staff_member"] == person.pk)
    people = owner.get(reverse("report-people"), NOVEMBER).json()["total"]
    services = owner.get(reverse("report-services"), NOVEMBER).json()
    return {
        "pay": (entry["services_count"], entry["services_value"], entry["commission"]),
        "people": (people["services"], people["revenue"], people["commission"]),
        "services": (services["total"]["count"], services["revenue"]),
        "add_ons": [(row["name"], row["count"], row["revenue"]) for row in services["add_ons"]],
    }


# --- Checkout ----------------------------------------------------------------------------------


def test_an_add_on_is_an_item_of_its_own(owner, salon, booking, lamp):
    sale = close(owner, booking, payments=[pay("card", "170.00")])

    service, add_on = sale["items"]
    assert (service["kind"], service["price"], service["commission_amount"]) == (
        "service",
        "120.00",
        "36.00",
    )
    assert add_on | {"id": None} == {
        "id": None,
        "position": 1,
        "kind": "addon",
        "booking_item": None,
        "booking_add_on": BookingItemAddOn.objects.get().pk,
        "service": salon.manicure.pk,
        "name": "Lampa LED",
        "staff_member": salon.ania.pk,
        "staff_member_name": "Ania Kowal",
        "list_price": "50.00",
        "discount": "0.00",
        "price": "50.00",
        "vat_rate": "8",
        "is_free": False,
        "purchase_cost": None,
        "commission_rate": "30.00",
        "commission_amount": "15.00",
        "voucher": None,
        "package": None,
    }
    assert revenue(sale) == {("treatments", "card"): Decimal(170)}


def test_the_same_total_everywhere(owner, salon, booking):
    close(owner, booking, payments=[pay("card", "170.00")])

    assert november(owner, salon.ania) == {
        "pay": (1, "170.00", "51.00"),
        "people": (1, "170.00", "51.00"),
        "services": (1, "170.00"),
        "add_ons": [("Lampa LED", 1, "50.00")],
    }
    assert client_spend(salon.zofia) == Decimal(170)
    day = owner.get(reverse("report-payments"), {"period": "year"}).json()
    assert day["revenue"]["by_rate"] == {"23": "120.00", "8": "50.00"}


def test_the_rate_is_the_one_of_the_service_and_the_person_who_did_it(owner, salon, booking):
    day = dt.date(2026, 1, 1)
    set_rate(salon.tenant, salon.ola, Decimal(10), day)
    set_rate(salon.tenant, salon.ola, Decimal(40), day, service=salon.manicure)
    items = items_of(booking)
    items[0]["staff_member"] = salon.ola.pk

    # The add-on first: its person does not depend on the order.
    sale = close(owner, booking, items[::-1], [pay("card", "170.00")])

    assert [
        (row["kind"], row["staff_member"], row["commission_amount"]) for row in sale["items"]
    ] == [("addon", salon.ola.pk, "20.00"), ("service", salon.ola.pk, "48.00")]


def test_own_price_discount_and_free(owner, salon, booking):
    sale = close(
        owner,
        booking,
        items_of(booking, list_price="60.00", discount="6.00"),
        [pay("card", "174.00")],
    )
    assert (sale["items"][1]["price"], sale["items"][1]["commission_amount"]) == ("54.00", "16.20")


@pytest.mark.parametrize(("setting", "commission"), [(False, "0.00"), (True, "15.00")])
def test_a_free_add_on_follows_the_setting_for_free_items(
    owner, salon, booking, setting, commission
):
    owner.patch(reverse("sale-sales-settings"), {"free_items_earn_commission": setting})

    sale = close(owner, booking, items_of(booking, is_free=True), [pay("card", "120.00")])

    assert (sale["total"], sale["items"][1]["commission_amount"]) == ("120.00", commission)
    assert november(owner, salon.ania)["add_ons"] == [("Lampa LED", 1, "0.00")]


def test_every_add_on_is_closed_or_removed(owner, salon, booking, pattern):
    extra = with_add_on(booking, pattern)
    items = items_of(booking)
    short = [row for row in items if row.get("booking_add_on") != extra.pk]
    card = [pay("card", "170.00")]

    missing = post(owner, booking, short, card)
    twice = post(owner, booking, items, card, removed_add_ons=[extra.pk])

    assert missing.json() == {
        "items": ["Każdy dodatek z wizyty musi być w rozliczeniu albo z niego usunięty: Zdobienie."]
    }
    assert twice.json() == {"items": ["Dodatek z wizyty jest w rozliczeniu dwa razy."]}
    sale = close(owner, booking, short, card, removed_add_ons=[extra.pk])
    assert sale["total"] == "170.00"
    item = booking.items.get()
    assert [row.name for row in item.add_ons.all()] == ["Lampa LED"]
    # The time was agreed with the client, so checkout never changes it.
    assert item.duration_minutes == 60
    history = owner.get(reverse("booking-history", args=[booking.pk])).json()
    assert ["Dodatek", "Zdobienie", None] in [
        [change["label"], change["old"], change["new"]]
        for entry in history
        for change in entry["changes"]
    ]


def test_an_add_on_chosen_during_the_visit(owner, salon, booking, pattern):
    item = booking.items.get()
    new = {"kind": "addon", "booking_item": item.pk, "add_on": pattern.pk, "list_price": "35.00"}

    sale = close(owner, booking, [*items_of(booking), new], [pay("card", "205.00")])

    added = BookingItemAddOn.objects.get(add_on=pattern)
    assert sale["items"][2]["booking_add_on"] == added.pk
    assert (added.booking_item, added.price, added.extra_minutes) == (item, Decimal(35), 0)
    item.refresh_from_db()
    assert item.duration_minutes == 60


def test_only_add_ons_that_fit_a_service_of_the_visit(owner, salon, booking, lamp, pattern):
    item = booking.items.get()
    other = visit(salon, start=at(12, date=PAST_MONDAY))
    foreign = with_add_on(other, pattern)
    foot = make_add_on(salon.pedicure, "Parafina", "30")
    old = make_add_on(salon.manicure, "Stary", "30", is_archived=True)

    def problem(row, **extra):
        items = [*items_of(booking), *([{"kind": "addon"} | row] if row is not None else [])]
        response = post(owner, booking, items, [pay("card", "170.00")], **extra)
        assert response.status_code == 400, response.json()
        return response.json()["items"][0]

    def new(add_on, to=item):
        return {"booking_item": to.pk, "add_on": add_on.pk}

    assert problem({"booking_add_on": foreign.pk}) == (
        "Nie można tu rozliczyć dodatku z innej wizyty."
    )
    assert problem(None, removed_add_ons=[foreign.pk]) == (
        "Nie można tu usunąć dodatku z innej wizyty."
    )
    assert problem(new(foot)) == "Parafina nie pasuje do usługi Manicure hybrydowy."
    assert problem(new(old)) == "Stary jest w archiwum."
    assert problem(new(lamp)) == "Lampa LED jest na liście dwa razy."
    choose = "Wybierz dodatek i usługę z wizyty, do której należy."
    assert problem(new(pattern, other.items.get())) == choose
    assert problem({}) == choose


def test_add_ons_of_another_business_are_refused(api_client_for, tenant_b, booking):
    other = api_client_for(tenant_b)
    add_on = BookingItemAddOn.objects.get()

    response = other.post(
        SALES,
        {
            "items": [
                {"kind": "addon", "booking_add_on": add_on.pk, "add_on": add_on.add_on_id},
            ],
            "removed_add_ons": [add_on.pk],
        },
        format="json",
    )

    assert response.status_code == 400
    assert set(response.json()) == {"items", "removed_add_ons"}


def test_the_draft_lists_them_under_their_service(owner, booking, lamp):
    lamp.price = Decimal(60)
    lamp.save()

    body = owner.get(reverse("sale-draft"), {"booking": booking.pk}).json()

    assert body["items"][0]["price"] == "120.00"
    assert body["items"][0]["add_ons"] == [
        {
            "booking_add_on": BookingItemAddOn.objects.get().pk,
            "add_on": lamp.pk,
            "name": "Lampa LED",
            "price": "50.00",
            "catalog_price": "60.00",
            "vat_rate": "8",
        }
    ]


# --- Karnety and vouchers ----------------------------------------------------------------------


def test_a_karnet_covers_the_service_only(owner, salon, booking):
    package = make_package(salon)
    covered = {"method": "package", "item": 0, "package": package.pk}

    refused = post(owner, booking, payments=[covered | {"item": 1}, pay("card", "120.00")])
    sale = close(owner, booking, payments=[covered, pay("card", "50.00")])

    assert refused.json() == {"payments": ["Karnetem można zapłacić tylko za usługę."]}
    # A treatment of this karnet is worth 100 zł.
    assert sale["total"] == "150.00"
    assert revenue(sale) == {("treatments", "card"): Decimal(50)}
    assert november(owner, salon.ania)["pay"] == (1, "150.00", "45.00")
    assert client_spend(salon.zofia) == Decimal(50)


@pytest.fixture
def make_voucher(salon):
    def make(kind, value, service=None):
        return Voucher.objects.create(
            tenant=salon.tenant,
            kind=kind,
            code=f"KOD{value}",
            value=Decimal(value),
            balance=Decimal(value),
            service=service,
            valid_until=dt.date(2099, 1, 1),
        )

    return make


def test_a_service_voucher_never_pays_for_an_add_on(owner, salon, booking, make_voucher):
    code = make_voucher("service", "170", salon.manicure).code

    refused = post(owner, booking, payments=[pay("voucher", "170.00", voucher_code=code)])
    sale = close(
        owner,
        booking,
        payments=[pay("voucher", "120.00", voucher_code=code), pay("cash", "50.00")],
    )

    assert refused.json() == {"payments": [f"Voucher {code} zapłaci tu najwyżej 120,00 zł."]}
    assert revenue(sale) == {("treatments", "cash"): Decimal(50)}


def test_an_amount_voucher_pays_for_both(owner, salon, booking, make_voucher):
    voucher = make_voucher("amount", "200")

    sale = close(owner, booking, payments=[pay("voucher", "170.00", voucher_code=voucher.code)])

    voucher.refresh_from_db()
    assert (voucher.balance, revenue(sale)) == (Decimal(30), {})


# --- Voiding -----------------------------------------------------------------------------------


def test_voiding_leaves_the_add_ons_in_the_visit(owner, salon, booking):
    sale = close(owner, booking, payments=[pay("card", "170.00")])
    owner.post(reverse("sale-void", args=[sale["id"]]), {"reason": "Pomyłka"})

    assert revenue(sale) == {}
    report = owner.get(reverse("report-services"), NOVEMBER).json()
    assert (report["revenue"], report["add_ons"]) == ("0.00", [])
    add_on = BookingItemAddOn.objects.get()
    services = [{"kind": "service", "booking_item": booking.items.get().pk}]

    again = close(owner, booking, services, [pay("card", "120.00")], removed_add_ons=[add_on.pk])

    assert again["total"] == "120.00"
    old = SaleItem.objects.get(sale_id=sale["id"], kind="addon")
    assert (old.name, old.price, old.booking_add_on) == ("Lampa LED", Decimal(50), None)


# --- Do rozliczenia ----------------------------------------------------------------------------


def test_closing_in_bulk_takes_the_add_ons(owner, salon, booking, pattern):
    """The karnet covers the first service; its add-on and the second service are paid."""
    make_package(salon, services=[salon.manicure])
    foot = add_item(salon, booking, salon.pedicure, salon.ania, at(11, date=PAST_MONDAY), "150")
    booking.refresh_from_db()

    response = owner.post(
        reverse("sale-bulk-close"),
        {"visits": [{"booking": booking.pk, "version": booking.version, "method": "cash"}]},
        format="json",
    )

    assert response.status_code == 200, response.json()
    sale = Sale.objects.get()
    assert [(row.kind, row.price) for row in sale.items.all()] == [
        ("service", Decimal(100)),
        ("service", foot.price),
        ("addon", Decimal(50)),
    ]
    assert revenue({"id": sale.pk}) == {("treatments", "cash"): Decimal(200)}


# --- Where they are shown ----------------------------------------------------------------------


def test_the_visit_shows_what_was_paid_for_them(owner, salon, booking):
    close(owner, booking, items_of(booking, discount="5.00"), [pay("card", "165.00")])

    sale = owner.get(reverse("booking-detail", args=[booking.pk])).json()["sale"]

    assert sale["items"] == [{"booking_item": booking.items.get().pk, "price": "120.00"}]
    assert sale["add_ons"] == [
        {"booking_add_on": BookingItemAddOn.objects.get().pk, "price": "45.00"}
    ]
    assert [row.price for row in last_services(salon.zofia)] == [Decimal(120)]


def test_a_person_sees_them_among_their_services(owner, staff_ania, salon, lamp):
    set_rate(salon.tenant, salon.ania, Decimal(30), dt.date(2026, 1, 1))
    booking = visit(salon, start=dt.datetime.now(dt.UTC))
    with_add_on(booking, lamp)
    close(owner, booking, payments=[pay("card", "170.00")])

    mine = staff_ania.get(reverse("payroll-my")).json()

    assert (mine["services_count"], mine["services_value"], mine["commission"]) == (
        1,
        "170.00",
        "51.00",
    )
    assert [(row["kind"], row["name"]) for row in mine["services"]] == [
        ("service", "Manicure hybrydowy"),
        ("addon", "Lampa LED"),
    ]


def test_the_file_of_the_services_report_sums_them_apart(owner, booking):
    close(owner, booking, payments=[pay("card", "170.00")])

    response = owner.get(reverse("report-export"), NOVEMBER | {"report": "services"})

    rows = list(
        load_workbook(io.BytesIO(response.content)).worksheets[0].iter_rows(values_only=True)
    )
    assert [row[:4] for row in rows[-5:]] == [
        ("Manicure", "Manicure hybrydowy", 1, 120),
        ("Usługi razem", None, 1, 120),
        ("Dodatki", "Lampa LED", 1, 50),
        ("Dodatki razem", None, 1, 50),
        ("Razem", None, None, 170),
    ]


def test_the_copy_of_her_data_has_them(owner, salon, booking):
    close(owner, booking, payments=[pay("card", "170.00")])

    response = owner.get(reverse("client-data-copy", args=[salon.zofia.pk]))

    book = load_workbook(io.BytesIO(response.content))
    cells = {
        sheet.title: [value for row in sheet.iter_rows(values_only=True) for value in row]
        for sheet in book
    }
    assert "Lampa LED (50,00 zł)" in cells["Wizyty"]
    assert "Lampa LED" in cells["Zakupy"]


def test_reception_closes_them_without_seeing_the_commission(
    api_client_for, tenant_a, salon, booking
):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    staff = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_OWN_EARNINGS])
    link(staff, salon.ola)

    assert post(staff, booking, payments=[pay("card", "170.00")]).status_code == 403
    sale = close(reception, booking, payments=[pay("card", "170.00")])
    assert sale["items"][1]["commission_amount"] is None
