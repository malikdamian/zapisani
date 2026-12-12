from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.models import StaffCost
from finance.staff_costs import previous_month, staff_cost_totals
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

DECEMBER = date(2026, 12, 1)
NOVEMBER = date(2026, 11, 1)
COSTS = reverse("staffcost-list")
MONTH = reverse("staffcost-month")
COPY = reverse("staffcost-copy-previous-month")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def person(tenant, first_name, is_active=True) -> StaffMember:
    return StaffMember.objects.create(tenant=tenant, first_name=first_name, is_active=is_active)


def cost(staff_member, month=DECEMBER, **amounts) -> StaffCost:
    return StaffCost.objects.create(
        tenant=staff_member.tenant, staff_member=staff_member, month=month, **amounts
    )


def detail(entry, action="detail"):
    return reverse(f"staffcost-{action}", kwargs={"pk": entry.pk})


def test_costs_are_entered_per_person_and_month(owner, tenant_a):
    ola = person(tenant_a, "Ola")

    response = owner.post(
        COSTS,
        {"staff_member": ola.pk, "month": "2026-12", "base_salary": "4000", "zus": "1500.50"},
        format="json",
    )

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "staff_member": ola.pk,
        "month": "2026-12",
        "base_salary": "4000.00",
        "commission": "0.00",
        "zus": "1500.50",
        "tax": "0.00",
        "other": "0.00",
        "total": "5500.50",
        "from_payroll": False,
    }
    assert StaffCost.objects.get().month == DECEMBER


def test_a_person_has_one_entry_per_month(owner, tenant_a):
    ola = person(tenant_a, "Ola")
    cost(ola)

    again = owner.post(COSTS, {"staff_member": ola.pk, "month": "2026-12"}, format="json")
    next_month = owner.post(COSTS, {"staff_member": ola.pk, "month": "2027-01"}, format="json")

    assert (again.status_code, again.json()) == (
        400,
        {"staff_member": ["Ta osoba ma już koszty w tym miesiącu."]},
    )
    assert next_month.status_code == 201


@pytest.mark.parametrize("month", ["2026-12-05", "12.2026", ""])
def test_the_month_is_written_as_yyyy_mm(owner, tenant_a, month):
    ola = person(tenant_a, "Ola")

    created = owner.post(COSTS, {"staff_member": ola.pk, "month": month}, format="json")
    listed = owner.get(MONTH, {"month": month})

    assert created.status_code == listed.status_code == 400
    assert "month" in created.json()
    assert "month" in listed.json()


def test_amounts_cannot_be_negative(owner, tenant_a):
    entry = cost(person(tenant_a, "Ola"))

    response = owner.patch(detail(entry), {"zus": "-1"}, format="json")

    assert response.status_code == 400
    assert "zus" in response.json()


def test_an_entry_keeps_its_person_and_month(owner, tenant_a):
    ola, ewa = person(tenant_a, "Ola"), person(tenant_a, "Ewa")
    entry = cost(ola, tax="300")

    response = owner.patch(
        detail(entry),
        {"base_salary": "4000", "staff_member": ewa.pk, "month": "2027-01"},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["total"] == "4300.00"
    entry.refresh_from_db()
    assert (entry.staff_member, entry.month) == (ola, DECEMBER)


def test_costs_cannot_be_entered_for_another_business(owner, tenant_b):
    stranger = person(tenant_b, "Obca")

    response = owner.post(COSTS, {"staff_member": stranger.pk, "month": "2026-12"}, format="json")

    assert response.status_code == 400
    assert "staff_member" in response.json()


def test_the_month_lists_active_people_and_everyone_with_costs(owner, tenant_a, tenant_b):
    ola = person(tenant_a, "Ola")
    person(tenant_a, "Ewa")
    kasia, zosia = person(tenant_a, "Kasia", is_active=False), person(tenant_a, "Zosia", False)
    cost(ola, base_salary="4000", zus="1000")
    cost(kasia, commission="1200.50", tax="99.50")
    cost(ola, month=NOVEMBER, base_salary="9999")
    cost(person(tenant_b, "Obca"), base_salary="7777")

    month = owner.get(MONTH, {"month": "2026-12"}).json()
    everyone = owner.get(MONTH, {"month": "2026-12", "include_inactive": "true"}).json()

    rows = {row["staff_member"]["first_name"]: row["cost"] for row in month["rows"]}
    assert list(rows) == ["Ewa", "Kasia", "Ola"]
    assert rows["Ewa"] is None
    assert rows["Ola"]["total"] == "5000.00"
    assert month["rows"][1]["staff_member"] == {
        "id": kasia.pk,
        "first_name": "Kasia",
        "last_name": "",
        "is_active": False,
    }
    assert month["month"] == "2026-12"
    assert month["totals"] == {
        "base_salary": "4000.00",
        "commission": "1200.50",
        "zus": "1000.00",
        "tax": "99.50",
        "other": "0.00",
        "total": "6300.00",
    }
    assert [row["staff_member"]["first_name"] for row in everyone["rows"]] == [
        "Ewa",
        "Kasia",
        "Ola",
        "Zosia",
    ]
    assert zosia.pk not in [row["staff_member"]["id"] for row in month["rows"]]


def test_the_total_counts_every_entry(tenant_a):
    ola, kasia = person(tenant_a, "Ola"), person(tenant_a, "Kasia", is_active=False)
    entries = [
        cost(ola, base_salary=Decimal("4000.10"), other=Decimal(15)),
        cost(kasia, commission=Decimal(800)),
        cost(ola, month=NOVEMBER, zus=Decimal(1000)),
    ]

    totals = staff_cost_totals(StaffCost.objects.for_tenant(tenant_a))

    assert totals["total"] == sum((entry.total for entry in entries), Decimal(0))
    assert totals["total"] == Decimal("5815.10")
    assert staff_cost_totals(StaffCost.objects.none())["total"] == Decimal(0)


def test_copying_the_previous_month_fills_in_only_missing_entries(owner, tenant_a):
    ola, ewa = person(tenant_a, "Ola"), person(tenant_a, "Ewa")
    kasia, zosia = person(tenant_a, "Kasia", is_active=False), person(tenant_a, "Zosia")
    november = {"base_salary": "4000", "commission": "1234.56", "zus": "1500", "tax": "200"}
    cost(ola, month=NOVEMBER, **november, other="50")
    cost(ewa, month=NOVEMBER, base_salary="3000")
    cost(kasia, month=NOVEMBER, base_salary="3000")
    cost(ewa, base_salary="3500")

    first = owner.post(COPY, {"month": "2026-12"}, format="json")
    second = owner.post(COPY, {"month": "2026-12"}, format="json")

    assert (first.status_code, first.json(), second.json()) == (200, {"copied": 1}, {"copied": 0})
    december = {entry.staff_member: entry for entry in StaffCost.objects.filter(month=DECEMBER)}
    assert set(december) == {ola, ewa}
    assert december[ola].total == Decimal("6984.56")
    assert december[ewa].base_salary == Decimal("3500")
    assert zosia not in december


def test_previous_month_crosses_the_year():
    assert previous_month(date(2027, 1, 1)) == DECEMBER
    assert previous_month(date(2026, 3, 31)) == date(2026, 2, 1)


def test_the_history_shows_changes(owner, tenant_a):
    entry = cost(person(tenant_a, "Ola"))
    owner.patch(detail(entry), {"base_salary": "4000", "zus": "1500"}, format="json")

    entries = owner.get(detail(entry, "history")).json()

    assert [item["action"] for item in entries] == ["changed", "created"]
    assert {change["label"] for change in entries[0]["changes"]} == {"Podstawa", "ZUS"}


@pytest.mark.parametrize(
    "role, permissions, can_read, can_change",
    [
        (Role.MANAGER, None, True, True),
        (Role.STAFF, [Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS], True, False),
        (Role.MANAGER, [Perm.VIEW_FINANCE, Perm.MANAGE_FINANCE], False, False),
        (Role.MANAGER, [Perm.VIEW_ALL_EARNINGS, Perm.MANAGE_FINANCE], False, False),
        (Role.RECEPTION, None, False, False),
    ],
)
def test_costs_need_view_finance_and_view_all_earnings(
    role, permissions, can_read, can_change, api_client_for, tenant_a
):
    client = api_client_for(tenant_a, role=role, permissions=permissions)
    ola = person(tenant_a, "Ola")
    entry = cost(person(tenant_a, "Ewa"))

    reads = [
        client.get(MONTH, {"month": "2026-12"}),
        client.get(detail(entry)),
        client.get(detail(entry, "history")),
    ]
    changes = [
        client.post(COSTS, {"staff_member": ola.pk, "month": "2026-12"}, format="json"),
        client.patch(detail(entry), {"zus": "1"}, format="json"),
        client.post(COPY, {"month": "2026-12"}, format="json"),
    ]

    assert {response.status_code for response in reads} == ({200} if can_read else {403})
    assert {response.status_code for response in changes} == ({200, 201} if can_change else {403})
