from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.dashboard import Period
from finance.models import RecurringExpense, RecurringExpenseOccurrence, StaffCost
from staff.models import StaffMember

from .helpers import category, make_expense, make_revenue, revenue_source

pytestmark = pytest.mark.django_db

SUMMARY = "finance-dashboard-summary"
MONTHLY = "finance-dashboard-monthly"
PRODUCTS = "Sprzedaż kosmetyków"
NOVEMBER = {"start": "2026-11", "end": "2026-11"}


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """Every period of 2026 has ended, unless a test sets another day."""

    def set_today(day):
        monkeypatch.setattr("finance.dashboard_api.tenant_today", lambda tenant: day)

    set_today(date(2027, 1, 15))
    return set_today


def staff_cost(tenant, month, **amounts) -> StaffCost:
    person, _ = StaffMember.objects.get_or_create(tenant=tenant, first_name="Anna")
    values = {field: Decimal(value) for field, value in amounts.items()}
    return StaffCost.objects.create(tenant=tenant, staff_member=person, month=month, **values)


@pytest.fixture
def entries(tenant_a, tenant_b):
    """November 2026: revenue 18 300, expenses 3 550 and staff costs 5 000."""
    make_revenue(tenant_a, date=date(2026, 11, 1), is_whole_month=True, gross_amount=Decimal(18000))
    make_revenue(
        tenant_a,
        date=date(2026, 11, 20),
        source=revenue_source(tenant_a, PRODUCTS),
        gross_amount=Decimal(300),
        purchase_cost=Decimal(180),
    )
    make_revenue(tenant_a, date=date(2026, 11, 21), gross_amount=Decimal(500), is_archived=True)
    make_revenue(tenant_a, date=date(2026, 12, 2), gross_amount=Decimal(860))
    make_revenue(tenant_a, date=date(2025, 11, 1), is_whole_month=True, gross_amount=Decimal(15000))

    make_expense(tenant_a, date=date(2026, 11, 10), gross_amount=Decimal(3000))
    make_expense(
        tenant_a,
        date=date(2026, 11, 15),
        gross_amount=Decimal(400),
        category=category(tenant_a, "Prąd"),
    )
    make_expense(
        tenant_a,
        date=date(2026, 11, 30),
        gross_amount=Decimal(150),
        category=category(tenant_a, "Strona internetowa"),
    )
    make_expense(tenant_a, date=date(2026, 11, 25), gross_amount=Decimal(999), is_archived=True)
    make_expense(tenant_a, date=date(2026, 12, 10), gross_amount=Decimal(3000))
    make_expense(tenant_a, date=date(2025, 11, 10), gross_amount=Decimal(2800))

    staff_cost(tenant_a, date(2026, 11, 1), base_salary="4000", zus="1000")
    staff_cost(tenant_a, date(2026, 12, 1), base_salary="4000")
    staff_cost(tenant_a, date(2025, 11, 1), base_salary="4500")

    # Waiting for confirmation, so not an expense yet.
    recurring = RecurringExpense.objects.create(
        tenant=tenant_a,
        name="Czynsz",
        category=category(tenant_a),
        gross_amount=Decimal(3000),
        payment_method="transfer",
        frequency="monthly",
        first_due_date=date(2026, 11, 5),
    )
    RecurringExpenseOccurrence.objects.create(
        tenant=tenant_a, recurring_expense=recurring, due_date=date(2026, 11, 5)
    )

    make_revenue(tenant_b, date=date(2026, 11, 10), gross_amount=Decimal(7777))
    make_expense(tenant_b, date=date(2026, 11, 10), gross_amount=Decimal(6666))
    staff_cost(tenant_b, date(2026, 11, 1), base_salary="5555")


def summary(client, **params):
    response = client.get(reverse(SUMMARY), params or NOVEMBER)
    assert response.status_code == 200
    return response.json()


def monthly(client, **params):
    response = client.get(reverse(MONTHLY), params)
    assert response.status_code == 200
    return response.json()["months"]


# --- Totals ------------------------------------------------------------------------------------


def test_the_totals_of_a_month(owner, entries):
    body = summary(owner)

    assert body["start"] == body["end"] == "2026-11"
    assert body["includes_staff_costs"] is True
    assert body["totals"] == {
        "revenue": "18300.00",
        "expenses": "8550.00",
        "profit": "9750.00",
        "margin": "53.3",
    }


def test_a_month_is_compared_with_the_month_before(owner, tenant_a, entries):
    make_revenue(tenant_a, date=date(2026, 10, 1), is_whole_month=True, gross_amount=Decimal(12000))
    make_expense(tenant_a, date=date(2026, 10, 10), gross_amount=Decimal(2000))
    staff_cost(tenant_a, date(2026, 10, 1), base_salary="4000")

    body = summary(owner)

    assert body["until"] is None
    assert body["comparison"] == {"start": "2026-10", "end": "2026-10", "until": None}
    assert body["previous"] == {
        "revenue": "12000.00",
        "expenses": "6000.00",
        "profit": "6000.00",
        "margin": "50.0",
    }


def test_a_range_is_compared_with_the_same_months_a_year_earlier(owner, entries):
    body = summary(owner, start="2026-11", end="2026-12")

    assert body["comparison"] == {"start": "2025-11", "end": "2025-12", "until": None}
    assert body["previous"] == {
        "revenue": "15000.00",
        "expenses": "7300.00",
        "profit": "7700.00",
        "margin": "51.3",
    }


def test_a_month_in_progress_counts_up_to_today(owner, tenant_a, entries, today):
    today(date(2026, 12, 10))
    make_expense(tenant_a, date=date(2026, 12, 20), gross_amount=Decimal(500))

    body = summary(owner, start="2026-12", end="2026-12")

    assert body["until"] == "2026-12-10"
    assert body["totals"]["revenue"] == "860.00"
    assert body["totals"]["expenses"] == "7000.00"
    # The same days of November: the whole-month revenue is dated on the first.
    assert body["comparison"] == {"start": "2026-11", "end": "2026-11", "until": "2026-11-10"}
    assert body["previous"] == {
        "revenue": "18000.00",
        "expenses": "8000.00",
        "profit": "10000.00",
        "margin": "55.6",
    }


def test_a_year_in_progress_is_compared_up_to_the_same_day(owner, entries, today):
    today(date(2026, 11, 15))

    body = summary(owner, start="2026-01", end="2026-12")

    assert body["until"] == "2026-11-15"
    # December's staff costs and the expenses after the 15th are not counted yet.
    assert body["totals"]["revenue"] == "18000.00"
    assert body["totals"]["expenses"] == "8400.00"
    assert body["comparison"] == {"start": "2025-01", "end": "2025-12", "until": "2025-11-15"}
    assert body["previous"]["expenses"] == "7300.00"


def test_a_month_in_progress_is_compared_with_as_many_days_as_the_month_before_has():
    march = Period(date(2027, 3, 1), date(2027, 3, 1), until=date(2027, 3, 31))

    assert march.compared() == Period(date(2027, 2, 1), date(2027, 2, 1), until=date(2027, 2, 28))


def test_a_range_of_months(owner, entries):
    totals = summary(owner, start="2026-11", end="2026-12")["totals"]

    assert (totals["revenue"], totals["expenses"], totals["profit"]) == (
        "19160.00",
        "15550.00",
        "3610.00",
    )


def test_without_revenue_there_is_no_margin(owner, entries):
    totals = summary(owner, start="2026-10", end="2026-10")["totals"]

    assert totals == {"revenue": "0.00", "expenses": "0.00", "profit": "0.00", "margin": None}


def test_the_totals_equal_the_entries_in_the_lists(owner, entries):
    month = {"date_after": "2026-11-01", "date_before": "2026-11-30", "is_archived": "false"}
    revenue = owner.get(reverse("revenue-list"), month).json()
    expenses = owner.get(reverse("expense-list"), month).json()
    staff = owner.get(reverse("staffcost-month"), {"month": "2026-11"}).json()

    totals = summary(owner)["totals"]

    assert Decimal(totals["revenue"]) == sum(Decimal(row["gross_amount"]) for row in revenue)
    assert Decimal(totals["expenses"]) == sum(
        Decimal(row["gross_amount"]) for row in expenses
    ) + Decimal(staff["totals"]["total"])


# --- Breakdowns --------------------------------------------------------------------------------


def test_expenses_by_group_and_category_largest_first(owner, tenant_a, entries):
    groups = summary(owner)["expense_groups"]

    assert [(row["name"], row["total"], row["is_system"]) for row in groups] == [
        ("Pracownicy", "5000.00", True),
        ("Utrzymanie lokalu", "3400.00", False),
        ("Marketing", "150.00", False),
    ]
    anna = StaffMember.objects.get(tenant=tenant_a, first_name="Anna")
    assert groups[0]["categories"] == [{"id": anna.pk, "name": "Anna", "total": "5000.00"}]
    assert groups[1]["categories"] == [
        {"id": category(tenant_a).pk, "name": "Czynsz za wynajem", "total": "3000.00"},
        {"id": category(tenant_a, "Prąd").pk, "name": "Prąd", "total": "400.00"},
    ]


def test_revenue_by_source_largest_first(owner, tenant_a, entries):
    assert summary(owner)["revenue_sources"] == [
        {"id": revenue_source(tenant_a).pk, "name": "Zabiegi", "total": "18000.00"},
        {"id": revenue_source(tenant_a, PRODUCTS).pk, "name": PRODUCTS, "total": "300.00"},
    ]


# --- Monthly -----------------------------------------------------------------------------------


def test_each_month_with_the_same_month_a_year_earlier(owner, entries):
    months = monthly(owner, start="2026-11", end="2026-12")

    assert months == [
        {
            "month": "2026-11",
            "revenue": "18300.00",
            "expenses": "8550.00",
            "profit": "9750.00",
            "previous_revenue": "15000.00",
            "previous_expenses": "7300.00",
            "previous_profit": "7700.00",
        },
        {
            "month": "2026-12",
            "revenue": "860.00",
            "expenses": "7000.00",
            "profit": "-6140.00",
            "previous_revenue": "0.00",
            "previous_expenses": "0.00",
            "previous_profit": "0.00",
        },
    ]


def test_a_year_has_every_month(owner, entries):
    months = monthly(owner, start="2026-01", end="2026-12")

    assert [row["month"] for row in months] == [f"2026-{month:02}" for month in range(1, 13)]
    assert sum(Decimal(row["revenue"]) for row in months) == Decimal("19160.00")


# --- Staff costs and permissions ---------------------------------------------------------------


def test_staff_costs_are_left_out_without_view_all_earnings(api_client_for, tenant_a, entries):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_FINANCE])

    body = summary(client)
    months = monthly(client, **NOVEMBER)

    assert body["includes_staff_costs"] is False
    assert body["totals"]["expenses"] == "3550.00"
    assert summary(client, start="2026-11", end="2026-12")["previous"]["expenses"] == "2800.00"
    assert "Pracownicy" not in [row["name"] for row in body["expense_groups"]]
    assert (months[0]["expenses"], months[0]["previous_expenses"]) == ("3550.00", "2800.00")


@pytest.mark.parametrize(
    "role, permissions, allowed",
    [
        (Role.MANAGER, None, True),
        (Role.STAFF, [Perm.VIEW_FINANCE], True),
        (Role.STAFF, None, False),
        (Role.RECEPTION, [Perm.VIEW_ALL_EARNINGS], False),
    ],
)
def test_the_dashboard_needs_view_finance(role, permissions, allowed, api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    responses = [client.get(reverse(name), NOVEMBER) for name in (SUMMARY, MONTHLY)]

    assert {response.status_code for response in responses} == ({200} if allowed else {403})


# --- Period ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "params, field, message",
    [
        ({"start": "2026-13", "end": "2026-12"}, "start", "Podaj miesiąc w formacie RRRR-MM."),
        ({"start": "2026-11"}, "end", "To pole jest wymagane."),
        (
            {"start": "2026-11", "end": "2026-10"},
            "end",
            "Ostatni miesiąc nie może być wcześniejszy niż pierwszy.",
        ),
        ({"start": "2024-01", "end": "2027-01"}, "end", "Wybierz najwyżej 36 miesięcy."),
    ],
)
def test_wrong_periods_are_rejected(owner, params, field, message):
    for name in (SUMMARY, MONTHLY):
        response = owner.get(reverse(name), params)

        assert response.status_code == 400
        assert response.json() == {field: [message]}
