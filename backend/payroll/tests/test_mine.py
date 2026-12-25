"""Moje zarobki (PAY-3): only the account's own person, live from closed visits."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Role
from finance.recurring import tenant_today
from payroll.models import PayAgreement, PayrollEntry, PayrollMonth, PayrollStatus
from sales.tests.conftest import at, link, visit
from staff.models import CommissionRate

pytestmark = pytest.mark.django_db

MY = reverse("payroll-my")


def close(client, booking, payments):
    booking.refresh_from_db()
    body = {
        "booking": booking.pk,
        "version": booking.version,
        "items": [{"kind": "service", "booking_item": item.pk} for item in booking.items.all()],
        "payments": payments,
    }
    response = client.post(reverse("sale-list"), body, format="json")
    assert response.status_code == 201, response.json()


@pytest.fixture
def rates(salon):
    for target, rate in [({}, "30.00"), ({"category": salon.manicure.category}, "25.00")]:
        CommissionRate.objects.create(
            tenant=salon.tenant,
            staff_member=salon.ania,
            rate=Decimal(rate),
            valid_from=dt.date(2026, 1, 1),
            **target,
        )


def test_a_person_sees_her_commission_right_after_a_visit_is_closed(
    owner, staff_ania, salon, rates
):
    today = tenant_today(salon.tenant)
    PayAgreement.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ania,
        gross_salary=Decimal(3000),
        valid_from=dt.date(2026, 1, 1),
    )
    close(owner, visit(salon, start=at(10, date=today)), [{"method": "card", "amount": "120.00"}])
    close(
        owner,
        visit(salon, person=salon.ola, start=at(12, date=today)),
        [{"method": "cash", "amount": "120.00"}],
    )

    pay = staff_ania.get(MY).json()

    assert (pay["staff_member_name"], pay["month"]) == (str(salon.ania), str(today.replace(day=1)))
    assert (pay["services_count"], pay["services_value"], pay["commission"]) == (
        1,
        "120.00",
        "30.00",
    )
    assert (pay["contract_type"], pay["base_salary"], pay["gross_so_far"]) == (
        "employment",
        "3000.00",
        "3030.00",
    )
    assert pay["services"] == [
        {
            "date": str(today),
            "kind": "service",
            "name": "Manicure hybrydowy",
            "list_price": "120.00",
            "discount": "0.00",
            "price": "120.00",
            "is_free": False,
            "with_voucher": False,
            "commission_rate": "25.00",
            "commission_amount": "30.00",
        }
    ]
    assert pay["rates"] == [
        {"name": None, "rate": "30.00"},
        {"name": salon.manicure.category.name, "rate": "25.00"},
    ]


def test_only_approved_months_are_listed(staff_ania, salon):
    for month, status in [
        (dt.date(2026, 9, 1), PayrollStatus.APPROVED),
        (dt.date(2026, 10, 1), PayrollStatus.APPROVED),
        (dt.date(2026, 11, 1), PayrollStatus.DRAFT),
    ]:
        payroll = PayrollMonth.objects.create(tenant=salon.tenant, month=month, status=status)
        PayrollEntry.objects.create(
            tenant=salon.tenant,
            payroll=payroll,
            staff_member=salon.ania,
            services_count=10,
            commission=Decimal(400),
            net=Decimal(3000),
            net_correction=Decimal(3100) if month.month == 10 else None,
        )

    months = staff_ania.get(MY).json()["months"]

    assert months == [
        {"month": "2026-10-01", "services_count": 10, "commission": "400.00", "net": "3100.00"},
        {"month": "2026-09-01", "services_count": 10, "commission": "400.00", "net": "3000.00"},
    ]


def test_nobody_reads_another_persons_pay_here(staff_ania, salon):
    visit_day = tenant_today(salon.tenant)
    PayAgreement.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ola,
        gross_salary=Decimal(9000),
        valid_from=dt.date(2026, 1, 1),
    )

    pay = staff_ania.get(MY, {"staff_member": salon.ola.pk}).json()

    assert (pay["staff_member_name"], pay["base_salary"]) == (str(salon.ania), None)
    assert visit_day.day == int(pay["today"][-2:])
    assert staff_ania.get(reverse("payroll-month-for-month")).status_code == 403
    assert staff_ania.get(reverse("pay-agreement-list")).status_code == 403


def test_own_earnings_need_their_flag(api_client_for, tenant_a, salon):
    staff = api_client_for(tenant_a, role=Role.STAFF)
    link(staff, salon.ania)

    assert staff.get(MY).status_code == 403


def test_an_account_without_a_person_gets_404(api_client_for, tenant_a):
    response = api_client_for(tenant_a, role=Role.RECEPTION).get(MY)

    assert response.status_code == 404
    assert response.json()["detail"] == "Twoje konto nie jest połączone z osobą w Zespole."


def test_the_pace_is_rounded_to_10_zl():
    from payroll.mine import pace

    assert pace(Decimal("1668.00"), dt.date(2026, 12, 11)) == Decimal(4700)
    assert pace(Decimal(0), dt.date(2026, 12, 11)) is None
