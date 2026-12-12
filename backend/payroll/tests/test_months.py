"""Wynagrodzenia (PAY-2): the month's draft, corrections, approving into Finance, locks."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.models import StaffCost
from payroll.models import PayAgreement, PayrollEntry, PayrollMonth, PayrollStatus
from sales.models import Sale, SaleItem
from sales.tests.conftest import PAST_MONDAY, at, visit

pytestmark = pytest.mark.django_db

NOVEMBER = dt.date(2026, 11, 1)
FOR_MONTH = reverse("payroll-month-for-month")


def contract(shop, person, gross="3000.00", valid_from=dt.date(2026, 1, 1), **fields):
    return PayAgreement.objects.create(
        tenant=shop.tenant,
        staff_member=person,
        gross_salary=Decimal(gross),
        valid_from=valid_from,
        **fields,
    )


def sold(shop, person, day, price, commission):
    sale = Sale.objects.create(tenant=shop.tenant, date=day, performed_on=day, total=Decimal(price))
    SaleItem.objects.create(
        tenant=shop.tenant,
        sale=sale,
        kind="service",
        name="Manicure hybrydowy",
        staff_member=person,
        list_price=Decimal(price),
        price=Decimal(price),
        commission_rate=Decimal(30),
        commission_amount=Decimal(commission),
    )
    return sale


def november(client):
    return client.get(FOR_MONTH, {"month": "2026-11-20"}).json()


def entry_of(month, person):
    return next(row for row in month["entries"] if row["staff_member"] == person.pk)


@pytest.fixture
def paid_month(salon):
    """Ania: 3000 zł on contract and 1806 zł commission, 4806 zł gross like the 2026 minimum
    wage; Ola: commission without a contract."""
    contract(salon, salon.ania)
    sold(salon, salon.ania, dt.date(2026, 11, 3), "3000.00", "1000.00")
    sold(salon, salon.ania, dt.date(2026, 11, 28), "2600.00", "806.00")
    sold(salon, salon.ola, dt.date(2026, 11, 4), "500.00", "150.00")
    sold(salon, salon.ania, dt.date(2026, 12, 1), "900.00", "270.00")
    return salon


def test_the_draft_counts_the_month_services_and_contracts(owner, paid_month):
    month = november(owner)
    ania = entry_of(month, paid_month.ania)
    ola = entry_of(month, paid_month.ola)

    assert (month["month"], month["status"]) == ("2026-11-01", "draft")
    assert {key: ania[key] for key in ("services_count", "services_value", "commission")} == {
        "services_count": 2,
        "services_value": "5600.00",
        "commission": "1806.00",
    }
    assert (ania["contract_type"], ania["base_salary"], ania["gross"]) == (
        "employment",
        "3000.00",
        "4806.00",
    )
    # ZUS is the employee's 658,91 zł, health 373,24 zł and the salon's 984,28 zł.
    assert (ania["zus"], ania["tax"], ania["net"], ania["cost"]) == (
        "2016.43",
        "168.00",
        "3605.85",
        "5790.28",
    )
    assert ania["steps"][0] == {
        "key": "pension_employee",
        "amount": "469.07",
        "base": "4806.00",
        "rate": "9.76",
    }
    assert (ola["contract_type"], ola["gross"], ola["zus"], ola["net"]) == (
        None,
        "150.00",
        "0.00",
        "150.00",
    )
    assert month["totals"]["services_count"] == 3
    assert month["totals"]["cost"] == "5940.28"


def test_the_draft_follows_voided_sales_and_keeps_corrections(owner, paid_month):
    november(owner)
    entry = PayrollEntry.objects.get(staff_member=paid_month.ola)
    owner.patch(
        reverse("payroll-entry-detail", args=[entry.pk]),
        {"other": "100.00", "correction_note": "Premia świąteczna"},
        format="json",
    )
    Sale.objects.filter(items__staff_member=paid_month.ola).update(is_voided=True)

    ola = entry_of(november(owner), paid_month.ola)

    assert (ola["services_count"], ola["commission"], ola["other"], ola["cost"]) == (
        0,
        "0.00",
        "100.00",
        "100.00",
    )
    assert ola["is_corrected"] is True


def test_reading_twice_saves_nothing_new(owner, paid_month):
    november(owner)
    entry = PayrollEntry.objects.get(staff_member=paid_month.ania)
    before = entry.history.count()

    november(owner)

    assert entry.history.count() == before


def test_a_correction_needs_a_note_and_replaces_the_amount(owner, paid_month):
    november(owner)
    url = reverse(
        "payroll-entry-detail", args=[PayrollEntry.objects.get(staff_member=paid_month.ania).pk]
    )

    refused = owner.patch(url, {"zus_correction": "2000.00"}, format="json")
    corrected = owner.patch(
        url, {"zus_correction": "2000.00", "correction_note": "Lista płac biura"}, format="json"
    )

    assert refused.json() == {"correction_note": ["Podaj, dlaczego kwota jest poprawiona."]}
    assert (corrected.json()["zus"], corrected.json()["calculated_zus"]) == ("2000.00", "2016.43")
    assert (corrected.json()["cost"], corrected.json()["is_corrected"]) == ("5773.85", True)
    assert november(owner)["totals"]["zus"] == "2000.00"


def test_open_visits_of_the_month_stop_the_approval(owner, paid_month):
    booking = visit(paid_month, start=at(10, date=PAST_MONDAY))
    month = november(owner)

    response = owner.post(reverse("payroll-month-approve", args=[month["id"]]), format="json")

    assert [row["id"] for row in month["open_visits"]] == [booking.pk]
    assert month["open_visits"][0]["client_name"] == "Zofia Lis"
    assert response.status_code == 400
    assert response.json() == ["Najpierw rozlicz albo odwołaj wizyty z tego miesiąca."]


def test_approving_writes_the_staff_costs_with_the_payroll_totals(owner, paid_month):
    month = november(owner)

    approved = owner.post(reverse("payroll-month-approve", args=[month["id"]]), format="json")
    finance = owner.get(reverse("staffcost-month"), {"month": "2026-11"}).json()

    assert approved.json()["status"] == "approved"
    ania = StaffCost.objects.get(staff_member=paid_month.ania)
    # 3605,85 zł net split 3000 : 1806 between base and commission.
    assert (ania.base_salary, ania.commission, ania.zus, ania.tax) == (
        Decimal("2250.84"),
        Decimal("1355.01"),
        Decimal("2016.43"),
        Decimal("168.00"),
    )
    assert finance["totals"]["total"] == approved.json()["totals"]["cost"] == "5940.28"
    assert PayrollEntry.objects.get(staff_member=paid_month.ania).staff_cost == ania


def test_typed_in_staff_costs_are_replaced_only_when_confirmed(owner, paid_month):
    typed = StaffCost.objects.create(
        tenant=paid_month.tenant, staff_member=paid_month.ania, month=NOVEMBER, base_salary=1
    )
    url = reverse("payroll-month-approve", args=[november(owner)["id"]])

    asked = owner.post(url, format="json")
    replaced = owner.post(url, {"replace_costs": True}, format="json")

    assert asked.status_code == 409
    assert asked.json()["people"] == [str(paid_month.ania)]
    assert replaced.status_code == 200
    typed.refresh_from_db()
    assert typed.total == Decimal("5790.28")
    assert StaffCost.objects.filter(staff_member=paid_month.ania).count() == 1


def test_an_approved_month_locks_its_sales_pay_and_staff_costs(owner, paid_month):
    month = november(owner)
    owner.post(reverse("payroll-month-approve", args=[month["id"]]), format="json")
    sale = Sale.objects.filter(performed_on=dt.date(2026, 11, 3)).get()
    entry = PayrollEntry.objects.get(staff_member=paid_month.ania)
    late = visit(paid_month, start=at(10, date=PAST_MONDAY))
    late.refresh_from_db()

    voided = owner.post(reverse("sale-void", args=[sale.pk]), {"reason": "Pomyłka"}, format="json")
    closed = owner.post(
        reverse("sale-list"),
        {
            "booking": late.pk,
            "version": late.version,
            "items": [{"kind": "service", "booking_item": late.items.get().pk}],
            "payments": [{"method": "card", "amount": "120.00"}],
        },
        format="json",
    )
    corrected = owner.patch(
        reverse("payroll-entry-detail", args=[entry.pk]),
        {"other": "1.00", "correction_note": "x"},
        format="json",
    )
    cost = owner.patch(
        reverse("staffcost-detail", args=[entry.staff_cost_id]), {"other": "1.00"}, format="json"
    )

    lock = [
        "Wynagrodzenia za ten miesiąc są zatwierdzone. Otwórz je ponownie w module "
        "Wynagrodzenia, aby zmienić sprzedaż z tego miesiąca."
    ]
    assert voided.json() == {"sale": lock}
    assert closed.json() == {"sale": lock}
    assert corrected.json() == {
        "non_field_errors": ["Ten miesiąc jest zatwierdzony. Najpierw otwórz go ponownie."]
    }
    assert cost.json()["non_field_errors"] == [
        "Ten wpis pochodzi z zatwierdzonych wynagrodzeń. Zmień go w module Wynagrodzenia."
    ]
    assert owner.get(reverse("staffcost-detail", args=[entry.staff_cost_id])).json()["from_payroll"]


def test_reopening_unlocks_the_month(owner, paid_month):
    month_id = november(owner)["id"]
    owner.post(reverse("payroll-month-approve", args=[month_id]), format="json")
    sale = Sale.objects.filter(performed_on=dt.date(2026, 11, 3)).get()

    reopened = owner.post(reverse("payroll-month-reopen", args=[month_id]), format="json")
    voided = owner.post(reverse("sale-void", args=[sale.pk]), {"reason": "Pomyłka"}, format="json")

    assert reopened.json()["status"] == "draft"
    assert voided.status_code == 200, voided.json()
    assert entry_of(november(owner), paid_month.ania)["commission"] == "806.00"


def test_the_higher_tax_rate_counts_earlier_months_of_the_year(owner, salon):
    contract(salon, salon.ania, gross="8000.00")
    october = PayrollMonth.objects.create(tenant=salon.tenant, month=dt.date(2026, 10, 1))
    PayrollEntry.objects.create(
        tenant=salon.tenant, payroll=october, staff_member=salon.ania, tax_base=Decimal(118000)
    )
    PayrollMonth.objects.filter(pk=october.pk).update(status=PayrollStatus.APPROVED)

    ania = entry_of(november(owner), salon.ania)

    assert (ania["tax"], ania["net"]) == ("1429.00", "4852.91")


def test_the_services_of_a_person(owner, paid_month):
    november(owner)
    entry = PayrollEntry.objects.get(staff_member=paid_month.ania)

    rows = owner.get(reverse("payroll-entry-services", args=[entry.pk])).json()

    assert [(row["date"], row["price"], row["commission_amount"]) for row in rows] == [
        ("2026-11-03", "3000.00", "1000.00"),
        ("2026-11-28", "2600.00", "806.00"),
    ]


def test_seeing_needs_finance_and_earnings_and_changing_needs_manage_finance(
    api_client_for, tenant_a, paid_month
):
    viewer = api_client_for(
        tenant_a, role=Role.RECEPTION, permissions=[Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS]
    )
    blind = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.VIEW_FINANCE])
    month = november(viewer)
    entry = month["entries"][0]["id"]

    assert blind.get(FOR_MONTH).status_code == 403
    assert viewer.post(reverse("payroll-month-approve", args=[month["id"]])).status_code == 403
    assert (
        viewer.patch(
            reverse("payroll-entry-detail", args=[entry]), {"other": "1"}, format="json"
        ).status_code
        == 403
    )
