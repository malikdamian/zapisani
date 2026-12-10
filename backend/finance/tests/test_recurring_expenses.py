from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.models import Expense, RecurringExpense, RecurringExpenseOccurrence
from finance.recurring import due_dates
from finance.tasks import create_due_recurring_expenses

from .helpers import category

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 8)
TEMPLATES = reverse("recurringexpense-list")
ENTRIES = reverse("recurringexpenseoccurrence-list")
CONFIRM_ALL = reverse("recurringexpenseoccurrence-confirm-all")


@pytest.fixture(autouse=True)
def today(monkeypatch):
    def set_today(day: date) -> None:
        monkeypatch.setattr("finance.recurring.tenant_today", lambda tenant: day)

    set_today(TODAY)
    return set_today


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def rent(tenant, **fields) -> RecurringExpense:
    values = {
        "name": "Czynsz",
        "category": category(tenant),
        "gross_amount": Decimal("3000.00"),
        "vat_rate": "23",
        "supplier": "Galeria Nowa",
        "payment_method": "transfer",
        "frequency": "monthly",
        "first_due_date": date(2026, 10, 10),
    } | fields
    return RecurringExpense.objects.create(tenant=tenant, **values)


def entry(recurring, due_date=date(2026, 11, 10)) -> RecurringExpenseOccurrence:
    return RecurringExpenseOccurrence.objects.create(
        tenant=recurring.tenant, recurring_expense=recurring, due_date=due_date
    )


def url(obj, action="detail"):
    name = "recurringexpense" if isinstance(obj, RecurringExpense) else "recurringexpenseoccurrence"
    return reverse(f"{name}-{action}", kwargs={"pk": obj.pk})


def dates(recurring) -> list[date]:
    return list(recurring.occurrences.order_by("due_date").values_list("due_date", flat=True))


@pytest.mark.parametrize(
    "frequency, first, end, expected",
    [
        (
            "monthly",
            date(2026, 1, 31),
            None,
            [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)],
        ),
        ("quarterly", date(2025, 11, 30), None, [date(2025, 11, 30), date(2026, 2, 28)]),
        (
            "yearly",
            date(2024, 2, 29),
            None,
            [date(2024, 2, 29), date(2025, 2, 28), date(2026, 2, 28)],
        ),
        ("monthly", date(2026, 1, 15), date(2026, 2, 15), [date(2026, 1, 15), date(2026, 2, 15)]),
    ],
)
def test_due_dates_keep_the_day_or_take_the_last_day_of_the_month(frequency, first, end, expected):
    recurring = RecurringExpense(frequency=frequency, first_due_date=first, end_date=end)

    assert list(due_dates(recurring, after=None, until=date(2026, 4, 30))) == expected
    assert list(due_dates(recurring, after=expected[0], until=date(2026, 4, 30))) == expected[1:]


def test_a_new_recurring_expense_brings_the_entries_already_due(owner, tenant_a):
    response = owner.post(
        TEMPLATES,
        {
            "name": "Czynsz",
            "category": category(tenant_a).pk,
            "gross_amount": "3000",
            "vat_rate": "23",
            "supplier": "Galeria Nowa",
            "payment_method": "transfer",
            "frequency": "monthly",
            "first_due_date": "2026-10-10",
        },
        format="json",
    )

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "name": "Czynsz",
        "category": category(tenant_a).pk,
        "gross_amount": "3000.00",
        "vat_rate": "23",
        "supplier": "Galeria Nowa",
        "payment_method": "transfer",
        "frequency": "monthly",
        "first_due_date": "2026-10-10",
        "end_date": None,
        "is_archived": False,
        "next_due_date": "2026-12-10",
    }
    recurring = RecurringExpense.objects.get()
    assert dates(recurring) == [date(2026, 10, 10), date(2026, 11, 10)]
    assert set(recurring.occurrences.values_list("status", flat=True)) == {"pending"}


def test_the_past_months_of_a_new_recurring_expense_can_be_skipped(owner, tenant_a, today):
    response = owner.post(
        TEMPLATES,
        {
            "name": "Czynsz",
            "category": category(tenant_a).pk,
            "gross_amount": "3000",
            "payment_method": "transfer",
            "frequency": "monthly",
            "first_due_date": "2026-10-05",
            "past_months": "skipped",
        },
        format="json",
    )
    recurring = RecurringExpense.objects.get()
    today(date(2027, 1, 5))
    create_due_recurring_expenses()

    assert response.status_code == 201
    assert "past_months" not in response.json()
    assert list(recurring.occurrences.order_by("due_date").values_list("due_date", "status")) == [
        (date(2026, 10, 5), "skipped"),
        (date(2026, 11, 5), "skipped"),
        (date(2026, 12, 5), "pending"),
        (date(2027, 1, 5), "pending"),
    ]


def test_the_task_catches_up_and_never_repeats_a_date(tenant_a, tenant_b, today):
    recurring = rent(tenant_a, first_due_date=date(2026, 9, 10))
    ended = rent(tenant_a, name="Leasing", end_date=date(2026, 10, 31))
    archived = rent(tenant_a, name="Stary abonament", is_archived=True)
    tenant_b.is_active = False
    tenant_b.save()
    closed_business = rent(tenant_b, category=category(tenant_b))

    assert create_due_recurring_expenses() == 4
    assert create_due_recurring_expenses() == 0
    today(date(2027, 1, 15))
    assert create_due_recurring_expenses() == 2

    assert dates(recurring) == [date(2026, m, 10) for m in (9, 10, 11, 12)] + [date(2027, 1, 10)]
    assert dates(ended) == [date(2026, 10, 10)]
    assert dates(archived) == dates(closed_business) == []


def test_a_changed_payment_day_does_not_add_a_second_entry_in_a_month(owner, tenant_a):
    recurring = rent(tenant_a, first_due_date=date(2026, 11, 5))
    entry(recurring, date(2026, 11, 5))
    entry(recurring, date(2026, 12, 5))

    response = owner.patch(url(recurring), {"first_due_date": "2026-11-07"}, format="json")

    assert response.json()["next_due_date"] == "2027-01-07"
    assert dates(recurring) == [date(2026, 11, 5), date(2026, 12, 5)]


def test_confirming_adds_the_expense_with_the_current_values(owner, tenant_a):
    pending = entry(rent(tenant_a))

    response = owner.post(url(pending, "confirm"), {}, format="json")

    assert response.status_code == 200
    expense = Expense.objects.get()
    assert response.json()["status"] == "confirmed"
    assert response.json()["expense"] == expense.pk
    assert (expense.date, expense.gross_amount, expense.net_amount, expense.vat_rate) == (
        date(2026, 11, 10),
        Decimal("3000.00"),
        Decimal("2439.02"),
        "23",
    )
    assert (expense.category, expense.supplier, expense.payment_method, expense.description) == (
        category(tenant_a),
        "Galeria Nowa",
        "transfer",
        "Czynsz",
    )
    assert expense.created_by == owner.user


def test_confirming_with_another_amount_and_date(owner, tenant_a):
    pending = entry(rent(tenant_a, name="Prąd", gross_amount=Decimal("400"), vat_rate="8"))

    response = owner.post(
        url(pending, "confirm"), {"gross_amount": "412.37", "date": "2026-11-14"}, format="json"
    )

    assert response.status_code == 200
    expense = Expense.objects.get()
    assert (expense.date, expense.gross_amount, expense.net_amount) == (
        date(2026, 11, 14),
        Decimal("412.37"),
        Decimal("381.82"),
    )


def test_entries_to_confirm_are_not_expenses(owner, tenant_a):
    entry(rent(tenant_a))

    assert owner.get(reverse("expense-list")).json() == []
    assert owner.get(reverse("expense-summary")).json()["count"] == 0


def test_an_entry_is_confirmed_or_skipped_once(owner, tenant_a):
    recurring = rent(tenant_a)
    confirmed, skipped = entry(recurring), entry(recurring, date(2026, 12, 10))
    owner.post(url(confirmed, "confirm"), {}, format="json")

    again = owner.post(url(confirmed, "confirm"), {}, format="json")
    skipping_confirmed = owner.post(url(confirmed, "skip"))
    skipping = owner.post(url(skipped, "skip"))
    confirming_skipped = owner.post(url(skipped, "confirm"), {}, format="json")

    error = {"detail": "Ten wpis jest już zatwierdzony albo pominięty."}
    assert (again.status_code, again.json()) == (400, error)
    assert (skipping_confirmed.status_code, confirming_skipped.status_code) == (400, 400)
    assert skipping.status_code == 200
    assert skipping.json() | {"recurring_expense": None} == {
        "id": skipped.pk,
        "recurring_expense": None,
        "due_date": "2026-12-10",
        "status": "skipped",
        "expense": None,
    }
    assert Expense.objects.count() == 1


def test_many_entries_are_confirmed_at_once(owner, tenant_a):
    recurring = rent(tenant_a)
    water = rent(tenant_a, name="Woda", gross_amount=Decimal("120.00"), vat_rate="")
    entries = [
        entry(recurring, date(2026, 12, 10)),
        entry(water, date(2026, 11, 15)),
        entry(recurring),
    ]

    response = owner.post(CONFIRM_ALL, {"ids": [item.pk for item in entries]}, format="json")

    assert response.status_code == 200
    assert [
        (row["recurring_expense"]["name"], row["due_date"], row["status"])
        for row in response.json()
    ] == [
        ("Czynsz", "2026-11-10", "confirmed"),
        ("Woda", "2026-11-15", "confirmed"),
        ("Czynsz", "2026-12-10", "confirmed"),
    ]
    assert sorted(Expense.objects.values_list("date", "gross_amount", "created_by")) == [
        (date(2026, 11, 10), Decimal("3000.00"), owner.user.pk),
        (date(2026, 11, 15), Decimal("120.00"), owner.user.pk),
        (date(2026, 12, 10), Decimal("3000.00"), owner.user.pk),
    ]


def test_confirming_many_entries_is_all_or_nothing(owner, tenant_a, tenant_b):
    recurring = rent(tenant_a)
    first, skipped = entry(recurring), entry(recurring, date(2026, 12, 10))
    owner.post(url(skipped, "skip"))
    foreign = entry(rent(tenant_b, category=category(tenant_b)))

    with_skipped = owner.post(CONFIRM_ALL, {"ids": [first.pk, skipped.pk]}, format="json")
    with_foreign = owner.post(CONFIRM_ALL, {"ids": [first.pk, foreign.pk]}, format="json")
    archived = category(tenant_a)
    archived.is_archived = True
    archived.save()
    with_archived_category = owner.post(CONFIRM_ALL, {"ids": [first.pk]}, format="json")

    assert (with_skipped.status_code, with_skipped.json()) == (
        400,
        {"detail": "Niektóre wpisy są już zatwierdzone albo pominięte."},
    )
    assert (with_foreign.status_code, with_foreign.json()) == (
        400,
        {"ids": ["Niektóre wpisy nie istnieją."]},
    )
    assert (with_archived_category.status_code, with_archived_category.json()) == (
        400,
        {"detail": "Kategoria kosztu stałego „Czynsz” jest zarchiwizowana. Wybierz w nim inną."},
    )
    first.refresh_from_db()
    assert first.status == "pending"
    assert not Expense.objects.exists()


def test_a_changed_recurring_expense_keeps_confirmed_expenses(owner, tenant_a):
    recurring = rent(tenant_a)
    first, second = entry(recurring), entry(recurring, date(2026, 12, 10))
    owner.post(url(first, "confirm"), {}, format="json")

    owner.patch(url(recurring), {"gross_amount": "3200"}, format="json")
    owner.post(url(second, "confirm"), {}, format="json")

    assert sorted(Expense.objects.values_list("gross_amount", flat=True)) == [
        Decimal("3000.00"),
        Decimal("3200.00"),
    ]


def test_entries_are_listed_by_status(owner, tenant_a):
    recurring = rent(tenant_a)
    pending, skipped = entry(recurring), entry(recurring, date(2026, 12, 10))
    owner.post(url(skipped, "skip"))

    listed = owner.get(ENTRIES, {"status": "pending"}).json()

    assert [item["id"] for item in listed] == [pending.pk]
    assert listed[0]["recurring_expense"] == {
        "id": recurring.pk,
        "name": "Czynsz",
        "category": category(tenant_a).pk,
        "gross_amount": "3000.00",
        "vat_rate": "23",
        "supplier": "Galeria Nowa",
        "payment_method": "transfer",
        "is_archived": False,
    }


def test_wrong_values_are_rejected(owner, tenant_a):
    recurring = rent(tenant_a)
    values = {
        "name": "Internet",
        "category": category(tenant_a).pk,
        "gross_amount": "99",
        "payment_method": "card",
        "frequency": "monthly",
        "first_due_date": "2026-12-01",
    }

    other_rate = owner.post(TEMPLATES, values | {"vat_rate": "other"}, format="json")
    ends_early = owner.post(TEMPLATES, values | {"end_date": "2026-11-30"}, format="json")
    patched = owner.patch(url(recurring), {"end_date": "2026-10-01"}, format="json")

    assert other_rate.status_code == ends_early.status_code == patched.status_code == 400
    assert other_rate.json() == {
        "vat_rate": ["Wybierz 23%, 8% albo brak VAT. Inną stawkę ustawisz w samym koszcie."]
    }
    assert (
        ends_early.json()
        == patched.json()
        == {"end_date": ["Data końca nie może być wcześniejsza niż data pierwszej płatności."]}
    )


def test_an_archived_category_cannot_be_used(owner, tenant_a):
    recurring = rent(tenant_a)
    pending = entry(recurring)
    archived = category(tenant_a)
    archived.is_archived = True
    archived.save()

    created = owner.post(
        TEMPLATES,
        {
            "name": "Czynsz 2",
            "category": archived.pk,
            "gross_amount": "1",
            "payment_method": "card",
            "frequency": "monthly",
            "first_due_date": "2026-12-20",
        },
        format="json",
    )
    confirmed = owner.post(url(pending, "confirm"), {}, format="json")

    assert created.status_code == confirmed.status_code == 400
    assert "category" in created.json()
    assert confirmed.json() == {
        "detail": "Kategoria tego kosztu stałego jest zarchiwizowana. "
        "Wybierz inną w koszcie stałym."
    }


def test_an_archived_recurring_expense_stops(owner, tenant_a, today):
    recurring = rent(tenant_a)

    response = owner.patch(url(recurring), {"is_archived": True}, format="json")
    today(date(2027, 3, 1))

    assert response.json()["next_due_date"] is None
    assert create_due_recurring_expenses() == 0
    assert dates(recurring) == []


def test_the_history_shows_changes(owner, tenant_a):
    recurring = rent(tenant_a)
    owner.patch(url(recurring), {"gross_amount": "3200"}, format="json")

    entries = owner.get(url(recurring, "history")).json()

    assert [item["action"] for item in entries] == ["changed", "created"]
    assert [change["label"] for change in entries[0]["changes"]] == ["Kwota brutto"]


@pytest.mark.parametrize(
    "role, permissions, can_read, can_change",
    [
        (Role.MANAGER, None, True, True),
        (Role.STAFF, [Perm.VIEW_FINANCE], True, False),
        (Role.RECEPTION, None, False, False),
    ],
)
def test_reading_needs_view_finance_and_changes_manage_finance(
    role, permissions, can_read, can_change, api_client_for, tenant_a
):
    client = api_client_for(tenant_a, role=role, permissions=permissions)
    recurring = rent(tenant_a)
    first, second = entry(recurring), entry(recurring, date(2026, 12, 10))
    third = entry(recurring, date(2027, 1, 10))

    reads = [
        client.get(TEMPLATES),
        client.get(ENTRIES),
        client.get(url(recurring, "history")),
        client.get(url(first, "history")),
    ]
    changes = [
        client.patch(url(recurring), {"name": "Czynsz za lokal"}, format="json"),
        client.post(url(first, "confirm"), {}, format="json"),
        client.post(url(second, "skip")),
        client.post(CONFIRM_ALL, {"ids": [third.pk]}, format="json"),
    ]

    assert {response.status_code for response in reads} == ({200} if can_read else {403})
    assert {response.status_code for response in changes} == ({200} if can_change else {403})
