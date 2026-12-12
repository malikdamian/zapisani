"""Contracts, payroll rates and a month's pay through the API (PAY-1)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.recurring import tenant_today
from payroll.models import PayAgreement, PayrollRates
from sales.models import Sale, SaleItem

pytestmark = pytest.mark.django_db

AGREEMENTS = reverse("pay-agreement-list")
CALCULATION = reverse("pay-agreement-calculation")
RATES = reverse("payroll-rates-list")


def agreement(client, person, **fields):
    body = {
        "staff_member": person.pk,
        "contract_type": "employment",
        "valid_from": "2026-01-01",
        "gross_salary": "4806.00",
    }
    return client.post(AGREEMENTS, body | fields, format="json")


def sale_item(shop, performed_on, commission, voided=False):
    sale = Sale.objects.create(
        tenant=shop.tenant,
        date=performed_on,
        performed_on=performed_on,
        total=Decimal(200),
        is_voided=voided,
    )
    SaleItem.objects.create(
        tenant=shop.tenant,
        sale=sale,
        kind="service",
        name="Manicure",
        staff_member=shop.ania,
        list_price=Decimal(200),
        price=Decimal(200),
        commission_amount=Decimal(commission),
    )


def test_a_contract_is_set_from_a_date_and_a_same_day_change_updates_it(owner, salon):
    created = agreement(owner, salon.ania, contract_type="mandate", sickness_insurance=True)
    changed = agreement(owner, salon.ania, gross_salary="5000.00")
    later = agreement(owner, salon.ania, valid_from="2026-07-01", contract_type="b2b")

    assert (created.status_code, changed.status_code, later.status_code) == (201, 200, 201)
    assert changed.json() | {"id": 0} == {
        "id": 0,
        "staff_member": salon.ania.pk,
        "contract_type": "employment",
        "gross_salary": "5000.00",
        "valid_from": "2026-01-01",
        "student_under_26": False,
        "sickness_insurance": False,
    }
    rows = owner.get(AGREEMENTS, {"staff_member": salon.ania.pk}).json()
    assert [(row["valid_from"], row["contract_type"]) for row in rows] == [
        ("2026-01-01", "employment"),
        ("2026-07-01", "b2b"),
    ]


def test_the_month_pay_uses_the_contract_of_its_first_day_and_the_visits_commission(
    owner,
    salon,
):
    agreement(owner, salon.ania, gross_salary="3000.00")
    agreement(owner, salon.ania, valid_from="2026-11-02", gross_salary="9000.00")
    sale_item(salon, dt.date(2026, 11, 5), "1000.00")
    sale_item(salon, dt.date(2026, 11, 30), "806.00")
    sale_item(salon, dt.date(2026, 11, 6), "500.00", voided=True)
    sale_item(salon, dt.date(2026, 12, 1), "700.00")

    pay = owner.get(CALCULATION, {"staff_member": salon.ania.pk, "month": "2026-11-15"}).json()

    assert (pay["month"], pay["agreement"]["valid_from"]) == ("2026-11-01", "2026-01-01")
    assert (pay["base_salary"], pay["commission"], pay["gross"]) == (
        "3000.00",
        "1806.00",
        "4806.00",
    )
    assert (pay["net"], pay["tax"], pay["cost"]) == ("3605.85", "168.00", "5790.28")
    assert pay["steps"][4] == {
        "key": "health",
        "amount": "373.24",
        "base": "4147.09",
        "rate": "9.00",
    }


def test_without_a_contract_there_is_no_pay(owner, salon):
    agreement(owner, salon.ania, valid_from="2026-12-02")

    response = owner.get(CALCULATION, {"staff_member": salon.ania.pk, "month": "2026-12-01"})

    assert response.status_code == 404
    assert response.json()["detail"] == "Ta osoba nie ma umowy w pierwszym dniu miesiąca."


def test_the_rates_list_starts_with_the_current_year(owner, tenant_a):
    year = tenant_today(tenant_a).year

    rows = owner.get(RATES).json()

    assert [row["year"] for row in rows] == [year]
    assert rows[0]["pension_employee"] == "9.76"


def test_a_new_year_keeps_the_salon_values_and_takes_the_law_changes(owner, tenant_a):
    PayrollRates.objects.create(tenant=tenant_a, year=2026, accident_employer=Decimal("0.93"))

    created = owner.post(RATES, {"year": 2027}, format="json")
    again = owner.post(RATES, {"year": 2027}, format="json")

    assert created.status_code == 201
    assert (created.json()["accident_employer"], created.json()["minimum_wage"]) == (
        "0.93",
        "4950.00",
    )
    assert again.json() == {"year": ["Ten rok ma już stawki."]}


def test_rates_are_changed_with_patch_and_keep_their_history(owner, tenant_a):
    row = PayrollRates.objects.create(tenant=tenant_a, year=2026)
    url = reverse("payroll-rates-detail", args=[row.pk])

    response = owner.patch(url, {"accident_employer": "0.93", "year": 2030}, format="json")
    history = owner.get(reverse("payroll-rates-history", args=[row.pk])).json()

    assert (response.json()["accident_employer"], response.json()["year"]) == ("0.93", 2026)
    assert len(history) == 2
    assert owner.put(url, {}, format="json").status_code == 405


def test_contract_options_belong_to_a_mandate(owner, salon):
    response = agreement(owner, salon.ania, student_under_26=True, sickness_insurance=True)

    assert (response.json()["student_under_26"], response.json()["sickness_insurance"]) == (
        False,
        False,
    )
    assert PayAgreement.objects.get().student_under_26 is False


@pytest.mark.parametrize(
    "permissions",
    [[Perm.MANAGE_STAFF], [Perm.VIEW_ALL_EARNINGS]],
    ids=["no-earnings", "no-staff"],
)
def test_contracts_need_manage_staff_and_view_all_earnings(
    api_client_for,
    tenant_a,
    salon,
    permissions,
):
    client = api_client_for(tenant_a, role=Role.RECEPTION, permissions=permissions)

    assert client.get(AGREEMENTS).status_code == 403
    assert agreement(client, salon.ania).status_code == 403
    assert client.get(CALCULATION, {"staff_member": salon.ania.pk}).status_code == 403


def test_rates_need_manage_settings(reception):
    assert reception.get(RATES).status_code == 403
    assert reception.post(RATES, {"year": 2027}, format="json").status_code == 403


def test_another_salons_person_is_refused(owner, api_client_for, tenant_b):
    from staff.models import StaffMember

    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Obca")

    assert agreement(owner, stranger).status_code == 400
    assert owner.get(CALCULATION, {"staff_member": stranger.pk}).status_code == 400
