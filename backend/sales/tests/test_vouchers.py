"""Vouchers (VCH-1): selling, paying with them, voiding, and the Vouchery endpoints."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.models import Revenue, RevenueKey
from finance.recurring import add_months, tenant_today
from sales.models import Voucher, VoucherKind
from sales.vouchers import ALPHABET, new_code, normalise_code

from .conftest import add_item, at, visit

pytestmark = pytest.mark.django_db

SALES = reverse("sale-list")
VOUCHERS = reverse("voucher-list")


def sell(client, salon, **item):
    body = {
        "client": salon.iwona.pk,
        "items": [
            {"kind": "voucher", "list_price": "300.00", "recipient_name": "Ola Nowak"} | item
        ],
        "payments": [{"method": "card", "amount": item.get("list_price", "300.00")}],
    }
    return client.post(SALES, body, format="json")


def close_with(client, booking, payments, items=None):
    booking.refresh_from_db()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": items or [{"kind": "service", "booking_item": i.pk} for i in booking.items.all()],
        "payments": payments,
    }
    return client.post(SALES, body, format="json")


def paper(tenant, code="PAPER1", value="200", **fields) -> Voucher:
    values = {
        "code": code,
        "kind": VoucherKind.AMOUNT,
        "value": Decimal(value),
        "balance": Decimal(value),
        "valid_until": add_months(tenant_today(tenant), 6),
    } | fields
    return Voucher.objects.create(tenant=tenant, **values)


def revenue_by_source(sale_id) -> dict[str, Decimal]:
    rows = Revenue.objects.filter(sale_id=sale_id, is_archived=False)
    return {row.source.system_key: row.gross_amount for row in rows}


# --- Codes -------------------------------------------------------------------------------------


def test_new_codes_have_eight_characters_without_look_alikes(tenant_a):
    code = new_code(tenant_a)

    assert len(code) == 8
    assert set(code) <= set(ALPHABET)
    assert not set("01OIL") & set(ALPHABET)
    assert normalise_code(" k7p4-m2xq ") == "K7P4M2XQ"


# --- Selling -----------------------------------------------------------------------------------


def test_selling_an_amount_voucher_brings_voucher_revenue(reception, salon):
    response = sell(reception, salon, recipient_name=" Ola Wrona ")

    assert response.status_code == 201, response.json()
    sale = response.json()
    voucher = Voucher.objects.get(sale_id=sale["id"])
    assert (voucher.kind, voucher.value, voucher.balance, voucher.buyer) == (
        VoucherKind.AMOUNT,
        Decimal(300),
        Decimal(300),
        salon.iwona,
    )
    assert voucher.valid_until == add_months(tenant_today(salon.tenant), 12)
    assert (voucher.recipient_name, len(voucher.code)) == ("Ola Wrona", 8)
    assert sale["items"][0]["name"] == "Voucher na 300,00 zł"
    assert sale["items"][0]["voucher"] == voucher.pk
    assert revenue_by_source(sale["id"]) == {RevenueKey.VOUCHERS: Decimal(300)}


def test_a_service_voucher_takes_the_service_price_and_a_typed_code(reception, salon):
    valid_until = add_months(tenant_today(salon.tenant), 3)

    response = sell(
        reception,
        salon,
        list_price="120.00",
        service=salon.manicure.pk,
        voucher_code="h3rw 9tka",
        valid_until=str(valid_until),
    )

    assert response.status_code == 201, response.json()
    voucher = Voucher.objects.get(code="H3RW9TKA")
    assert (voucher.kind, voucher.service, voucher.value, voucher.valid_until) == (
        VoucherKind.SERVICE,
        salon.manicure,
        Decimal(120),
        valid_until,
    )


def test_a_voucher_is_sold_at_its_value_and_with_a_free_code(reception, salon):
    paper(salon.tenant, code="TAKEN1")

    discounted = sell(reception, salon, discount="10.00")
    taken = sell(reception, salon, voucher_code="taken1")

    assert discounted.json() == {"items": ["Voucher sprzedaje się po jego wartości, bez rabatu."]}
    assert taken.json() == {"items": ["Voucher o kodzie TAKEN1 już istnieje."]}


@pytest.mark.parametrize("name", ["", "Ola", "   "], ids=["empty", "first-name", "spaces"])
def test_a_sold_voucher_needs_the_recipient_first_and_last_name(reception, salon, name):
    response = sell(reception, salon, recipient_name=name)

    assert response.json() == {"items": ["Podaj imię i nazwisko osoby, dla której jest voucher."]}


def test_a_voucher_for_a_client_takes_her_name(reception, salon):
    response = sell(reception, salon, recipient_name="", recipient=salon.zofia.pk)

    assert response.status_code == 201, response.json()
    voucher = Voucher.objects.get(sale_id=response.json()["id"])
    assert (voucher.recipient, voucher.recipient_name) == (salon.zofia, "Zofia Lis")


# --- Paying with a voucher ---------------------------------------------------------------------


def test_an_amount_voucher_pays_part_of_a_visit(owner, salon):
    voucher = paper(salon.tenant, value="100")
    booking = visit(salon)

    response = close_with(
        owner,
        booking,
        [
            {"method": "voucher", "amount": "100.00", "voucher_code": "paper1"},
            {"method": "card", "amount": "20.00"},
        ],
    )

    assert response.status_code == 201, response.json()
    voucher.refresh_from_db()
    assert voucher.balance == Decimal(0)
    assert revenue_by_source(response.json()["id"]) == {RevenueKey.TREATMENTS: Decimal(20)}


def test_a_voucher_sold_today_pays_tomorrow_and_finance_counts_it_once(reception, owner, salon):
    code = Voucher.objects.get(sale_id=sell(reception, salon).json()["id"]).code
    booking = visit(salon)

    paid = close_with(
        owner,
        booking,
        [{"method": "voucher", "amount": "120.00", "voucher_code": code}],
    )

    assert paid.status_code == 201, paid.json()
    total = sum(row.gross_amount for row in Revenue.objects.filter(is_archived=False))
    assert total == Decimal(300)
    assert Voucher.objects.get(code=code).balance == Decimal(180)


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"balance": Decimal(50)}, "Voucher PAPER1 ma tylko 50,00 zł."),
        ({"balance": Decimal(0)}, "Voucher PAPER1 jest już wykorzystany."),
        ({"is_voided": True}, "Voucher PAPER1 jest unieważniony."),
        ({"valid_until": dt.date(2026, 1, 31)}, "Voucher PAPER1 wygasł 31.01.2026."),
    ],
)
def test_a_voucher_pays_only_while_active_and_up_to_its_balance(owner, salon, fields, message):
    paper(salon.tenant, **fields)

    response = close_with(
        owner, visit(salon), [{"method": "voucher", "amount": "120.00", "voucher_code": "PAPER1"}]
    )

    assert response.json() == {"payments": [message]}


def test_an_unknown_code_is_refused(owner, salon):
    response = close_with(
        owner, visit(salon), [{"method": "voucher", "amount": "120.00", "voucher_code": "NOPE"}]
    )

    assert response.json() == {"payments": ["Nie ma vouchera o kodzie NOPE."]}


def test_a_service_voucher_pays_its_service_after_a_price_rise(owner, salon):
    voucher = paper(
        salon.tenant, kind=VoucherKind.SERVICE, service=salon.manicure, value="100", code="SRV1"
    )
    booking = visit(salon, price="150")

    response = close_with(
        owner, booking, [{"method": "voucher", "amount": "150.00", "voucher_code": "SRV1"}]
    )

    assert response.status_code == 201, response.json()
    voucher.refresh_from_db()
    assert voucher.balance == Decimal(0)


def test_a_service_voucher_pays_a_cheaper_service_with_a_warning(owner, salon):
    paper(salon.tenant, kind=VoucherKind.SERVICE, service=salon.pedicure, value="150", code="SRV2")
    booking = visit(salon)
    payments = [{"method": "voucher", "amount": "120.00", "voucher_code": "SRV2"}]

    warned = close_with(owner, booking, payments)
    booking.refresh_from_db()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": [{"kind": "service", "booking_item": booking.items.get().pk}],
        "payments": payments,
        "accept_warnings": True,
    }
    accepted = owner.post(SALES, body, format="json")

    assert warned.json() == {
        "warnings": ["Voucher SRV2 jest na: Pedicure; zapłaci za: Manicure hybrydowy."]
    }
    assert accepted.status_code == 201


def test_a_service_voucher_needs_a_service_it_can_pay(owner, salon):
    paper(salon.tenant, kind=VoucherKind.SERVICE, service=salon.manicure, value="50", code="SRV3")
    booking = visit(salon, service=salon.pedicure, price="150")

    response = close_with(
        owner, booking, [{"method": "voucher", "amount": "150.00", "voucher_code": "SRV3"}]
    )

    assert response.json() == {
        "payments": [
            "Voucher SRV3 jest na: Manicure hybrydowy; w tej sprzedaży nie ma nic, za co "
            "może zapłacić."
        ]
    }


def test_a_voucher_cannot_pay_for_another_voucher(reception, salon):
    paper(salon.tenant)
    body = {
        "items": [{"kind": "voucher", "list_price": "100.00", "recipient_name": "Ola Nowak"}],
        "payments": [{"method": "voucher", "amount": "100.00", "voucher_code": "PAPER1"}],
    }

    response = reception.post(SALES, body, format="json")

    assert response.json() == {"payments": ["Vouchera nie można opłacić innym voucherem."]}


# --- Voiding -----------------------------------------------------------------------------------


def test_voiding_a_sale_restores_the_voucher_it_used(owner, salon):
    voucher = paper(salon.tenant, value="200")
    booking = visit(salon)
    add_item(salon, booking, salon.consultation, salon.ania, at(11), "30")
    sale = close_with(
        owner, booking, [{"method": "voucher", "amount": "150.00", "voucher_code": "PAPER1"}]
    ).json()

    owner.post(reverse("sale-void", kwargs={"pk": sale["id"]}), {"reason": "Pomyłka"})

    voucher.refresh_from_db()
    assert voucher.balance == Decimal(200)


def test_voiding_a_sale_voids_its_unused_voucher_but_not_a_used_one(reception, owner, salon):
    unused = sell(reception, salon).json()
    used = sell(reception, salon).json()
    code = Voucher.objects.get(sale_id=used["id"]).code
    close_with(
        owner, visit(salon), [{"method": "voucher", "amount": "120.00", "voucher_code": code}]
    )

    voided = owner.post(reverse("sale-void", kwargs={"pk": unused["id"]}), {"reason": "Zwrot"})
    refused = owner.post(reverse("sale-void", kwargs={"pk": used["id"]}), {"reason": "Zwrot"})

    assert voided.status_code == 200
    assert Voucher.objects.get(sale_id=unused["id"]).is_voided
    assert refused.json() == {
        "sale": [f"Voucher {code} sprzedany w tej sprzedaży został już wykorzystany."]
    }


# --- Vouchery ----------------------------------------------------------------------------------


def test_the_list_filters_by_status_and_searches(owner, salon):
    paper(salon.tenant, code="ACTIVE1", buyer=salon.zofia)
    paper(salon.tenant, code="USED1", balance=Decimal(0))
    paper(salon.tenant, code="OLD1", valid_until=dt.date(2026, 1, 1))
    paper(salon.tenant, code="GIFT1", recipient_name="Marta Kowalczyk")

    def codes(**query):
        return sorted(row["code"] for row in owner.get(VOUCHERS, query).json())

    assert codes(status="active") == ["ACTIVE1", "GIFT1"]
    assert codes(status="used") == ["USED1"]
    assert codes(status="expired") == ["OLD1"]
    assert codes(q="zofia lis") == ["ACTIVE1"]
    assert codes(q="kowalczyk") == ["GIFT1"]
    assert codes(q="act ive1") == ["ACTIVE1"]
    assert owner.get(VOUCHERS).json()[0]["status"] in {"active", "used", "expired"}


def test_the_vouchers_of_the_client_come_first(reception, salon):
    paper(salon.tenant, code="OTHER1")
    paper(salon.tenant, code="BOUGHT1", buyer=salon.zofia)
    paper(salon.tenant, code="FORHER1", recipient=salon.zofia, recipient_name="Zofia Lis")
    paper(salon.tenant, code="NEWEST1")

    rows = reception.get(VOUCHERS, {"status": "active", "client": salon.zofia.pk}).json()

    assert [row["code"] for row in rows] == ["FORHER1", "BOUGHT1", "NEWEST1", "OTHER1"]
    assert [row["code"] for row in reception.get(VOUCHERS, {"q": "zofia"}).json()] == [
        "FORHER1",
        "BOUGHT1",
    ]


def test_the_summary_counts_sales_open_balances_and_soon_expiring(reception, owner, salon):
    sell(reception, salon)
    today = tenant_today(salon.tenant)
    paper(salon.tenant, code="SOON1", value="80", valid_until=today + dt.timedelta(days=10))
    paper(salon.tenant, code="OLD1", valid_until=today - dt.timedelta(days=1))

    body = owner.get(reverse("voucher-summary")).json()

    assert body == {
        "month": str(today.replace(day=1)),
        "sold_count": 1,
        "sold_total": "300.00",
        "open_total": "380.00",
        "expiring_count": 1,
        "expiring_total": "80.00",
    }


def test_lookup_finds_a_voucher_by_its_code(reception, salon):
    paper(salon.tenant, code="K7P4M2XQ")

    found = reception.get(reverse("voucher-lookup"), {"code": "k7p4 m2xq"})
    missing = reception.get(reverse("voucher-lookup"), {"code": "XXXX"})

    assert (found.json()["code"], found.json()["balance"]) == ("K7P4M2XQ", "200.00")
    assert missing.status_code == 404


def test_the_details_show_the_sale_and_the_uses(reception, owner, salon):
    sale = sell(reception, salon).json()
    voucher = Voucher.objects.get(sale_id=sale["id"])
    close_with(
        owner,
        visit(salon),
        [{"method": "voucher", "amount": "120.00", "voucher_code": voucher.code}],
    )

    body = owner.get(reverse("voucher-detail", kwargs={"pk": voucher.pk})).json()

    assert [(event["kind"], event["amount"]) for event in body["history"]] == [
        ("sold", "300.00"),
        ("used", "-120.00"),
    ]
    assert body["history"][0]["methods"] == ["card"]
    assert body["history"][1]["services"] == ["Manicure hybrydowy"]
    assert body["history"][1]["people"] == ["Ania Kowal"]


def test_manage_finance_adds_paper_vouchers_extends_and_voids_them(owner, reception, salon):
    body = {
        "code": "ab-12",
        "kind": "amount",
        "value": "150.00",
        "balance": "70.00",
        "valid_until": "2027-06-30",
    }

    refused = reception.post(VOUCHERS, body, format="json")
    created = owner.post(VOUCHERS, body, format="json")
    url = reverse("voucher-detail", kwargs={"pk": created.json()["id"]})
    extended = owner.patch(url, {"valid_until": "2027-12-31", "value": "999"}, format="json")
    voided = owner.post(
        reverse("voucher-void", kwargs={"pk": created.json()["id"]}), {"reason": "Zgubiony"}
    )

    assert refused.status_code == 403
    assert (created.json()["code"], created.json()["sale"]) == ("AB12", None)
    assert (extended.json()["valid_until"], extended.json()["value"]) == ("2027-12-31", "150.00")
    assert (voided.json()["status"], voided.json()["void_reason"]) == ("voided", "Zgubiony")
    assert reception.patch(url, {"valid_until": "2028-01-01"}, format="json").status_code == 403
    assert owner.post(VOUCHERS, body, format="json").json() == {
        "code": ["Voucher o kodzie AB12 już istnieje."]
    }


def test_a_paper_voucher_needs_a_consistent_kind_and_balance(owner, salon):
    base = {"code": "X123", "valid_until": "2027-06-30", "value": "100.00"}

    service_missing = owner.post(VOUCHERS, base | {"kind": "service"}, format="json")
    too_much = owner.post(VOUCHERS, base | {"kind": "amount", "balance": "120.00"}, format="json")

    assert service_missing.status_code == 400
    assert too_much.json() == {"balance": ["Saldo nie może być wyższe niż wartość."]}


def test_the_sums_of_vouchers_need_view_finance(api_client_for, tenant_a, reception):
    finance = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_FINANCE])

    assert reception.get(VOUCHERS).status_code == 200
    assert reception.get(reverse("voucher-summary")).status_code == 403
    assert finance.get(reverse("voucher-summary")).status_code == 200


def test_vouchers_need_checkout_the_cash_desk_or_finance(api_client_for, tenant_a, salon):
    closes = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.CLOSE_VISITS])
    nobody = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_OWN_SCHEDULE])

    assert closes.get(VOUCHERS).status_code == 200

    assert nobody.get(VOUCHERS).status_code == 403
    assert nobody.get(reverse("voucher-summary")).status_code == 403
