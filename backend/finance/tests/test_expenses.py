from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.models import Expense, RecurringExpense, RecurringExpenseOccurrence

from .helpers import category, make_expense

pytestmark = pytest.mark.django_db

EXPENSES = "expense-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def create(client, tenant, **fields):
    data = {
        "date": "2026-11-10",
        "gross_amount": "100.00",
        "category": category(tenant).pk,
        "payment_method": "card",
    } | fields
    return client.post(reverse(EXPENSES), data, format="json")


def patch(client, expense, **fields):
    url = reverse("expense-detail", kwargs={"pk": expense.pk})
    return client.patch(url, fields, format="json")


def listed(client, **params) -> list[str]:
    response = client.get(reverse(EXPENSES), params)
    assert response.status_code == 200
    return [row["supplier"] for row in response.json()]


# --- Recording ---------------------------------------------------------------------------------


def test_an_expense_needs_only_the_gross_amount(owner, tenant_a):
    response = create(owner, tenant_a, supplier="Wspólnota", description="Listopad")

    assert response.status_code == 201
    body = response.json()
    assert body | {"id": None, "created_at": None} == {
        "id": None,
        "date": "2026-11-10",
        "gross_amount": "100.00",
        "net_amount": None,
        "vat_rate": "",
        "vat_amount": None,
        "category": category(tenant_a).pk,
        "supplier": "Wspólnota",
        "payment_method": "card",
        "from_cash_box": False,
        "description": "Listopad",
        "is_archived": False,
        "attachments": [],
        "created_by": {
            "first_name": owner.user.first_name,
            "last_name": owner.user.last_name,
            "email": owner.user.email,
        },
        "created_at": None,
    }
    assert Expense.objects.get(pk=body["id"]).tenant == tenant_a


@pytest.mark.parametrize(
    "rate, net, vat",
    [("23", "81.30", "18.70"), ("8", "92.59", "7.41")],
)
def test_the_net_amount_is_calculated_from_the_gross_amount(owner, tenant_a, rate, net, vat):
    response = create(owner, tenant_a, vat_rate=rate)

    assert response.status_code == 201
    assert (response.json()["net_amount"], response.json()["vat_amount"]) == (net, vat)


def test_a_net_amount_sent_by_the_client_is_kept(owner, tenant_a):
    response = create(owner, tenant_a, vat_rate="23", net_amount="81.29")

    assert response.json()["net_amount"] == "81.29"


def test_another_rate_needs_the_net_amount(owner, tenant_a):
    missing = create(owner, tenant_a, vat_rate="other")
    given = create(owner, tenant_a, vat_rate="other", net_amount="95.24")

    assert missing.status_code == 400
    assert missing.json() == {"net_amount": ["Podaj kwotę netto."]}
    assert given.status_code == 201
    assert given.json()["vat_amount"] == "4.76"


@pytest.mark.parametrize(
    "fields, error_field",
    [
        ({"gross_amount": "0.00"}, "gross_amount"),
        ({"vat_rate": "other", "net_amount": "100.01"}, "net_amount"),
        ({"net_amount": "50.00"}, "vat_rate"),
        ({"payment_method": "voucher"}, "payment_method"),
    ],
)
def test_wrong_amounts_are_rejected(owner, tenant_a, fields, error_field):
    response = create(owner, tenant_a, **fields)

    assert response.status_code == 400
    assert error_field in response.json()


def test_a_new_gross_amount_recalculates_the_net_amount(owner, tenant_a):
    expense = make_expense(
        tenant_a, vat_rate="23", net_amount=Decimal("81.30"), gross_amount=Decimal("100.00")
    )

    assert patch(owner, expense, gross_amount="246.00").json()["net_amount"] == "200.00"
    assert patch(owner, expense, description="Faktura").json()["net_amount"] == "200.00"
    assert patch(owner, expense, vat_rate="").json()["net_amount"] is None


def test_archived_categories_cannot_be_chosen(owner, tenant_a):
    rent = category(tenant_a)
    rent.is_archived = True
    rent.save()
    marketing = category(tenant_a, "Strona internetowa").group
    marketing.is_archived = True
    marketing.save()

    for chosen in (rent, category(tenant_a, "Strona internetowa")):
        response = create(owner, tenant_a, category=chosen.pk)
        assert response.status_code == 400
        assert response.json() == {
            "category": ["Ta kategoria jest zarchiwizowana lub uzupełniana automatycznie."]
        }


def test_an_expense_keeps_its_archived_category(owner, tenant_a):
    expense = make_expense(tenant_a)
    rent = category(tenant_a)
    rent.is_archived = True
    rent.save()

    assert patch(owner, expense, description="Grudzień").status_code == 200
    assert patch(owner, expense, category=rent.pk).status_code == 200


def test_a_category_of_another_business_cannot_be_chosen(owner, tenant_a, tenant_b):
    response = create(owner, tenant_a, category=category(tenant_b).pk)

    assert response.status_code == 400
    assert "category" in response.json()


def test_the_history_shows_the_changes(owner, tenant_a):
    expense_id = create(owner, tenant_a, vat_rate="23").json()["id"]
    expense = Expense.objects.get(pk=expense_id)
    patch(owner, expense, gross_amount="123.00")

    entries = owner.get(reverse("expense-history", kwargs={"pk": expense_id})).json()

    assert [entry["action"] for entry in entries] == ["changed", "created"]
    assert {change["label"] for change in entries[0]["changes"]} == {
        "Kwota brutto",
        "Kwota netto",
    }
    assert "Dodał(a)" not in {change["label"] for change in entries[1]["changes"]}


# --- Permissions -------------------------------------------------------------------------------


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
    expense = make_expense(tenant_a)
    reads = [
        client.get(reverse(EXPENSES)),
        client.get(reverse("expense-summary")),
        client.get(reverse("expense-suppliers")),
        client.get(reverse("expense-form-defaults")),
        client.get(reverse("expense-history", kwargs={"pk": expense.pk})),
    ]
    changes = [
        create(client, tenant_a),
        patch(client, expense, description="X"),
        client.post(
            reverse("expense-bulk"), {"ids": [expense.pk], "action": "archive"}, format="json"
        ),
    ]

    assert {response.status_code for response in reads} == ({200} if can_read else {403})
    assert {response.status_code for response in changes} == (
        {201, 200, 204} if can_change else {403}
    )


def test_expenses_cannot_be_deleted_or_replaced(owner, tenant_a):
    url = reverse("expense-detail", kwargs={"pk": make_expense(tenant_a).pk})

    assert owner.delete(url).status_code == 405
    assert owner.put(url, {}, format="json").status_code == 405


# --- List, filters and totals ------------------------------------------------------------------


@pytest.fixture
def november(tenant_a):
    make_expense(tenant_a, supplier="Wspólnota", date=date(2026, 11, 1), payment_method="transfer")
    make_expense(
        tenant_a,
        supplier="Orlen",
        date=date(2026, 11, 20),
        category=category(tenant_a, "Strona internetowa"),
        gross_amount=Decimal("50.50"),
        vat_rate="23",
        net_amount=Decimal("41.06"),
    )
    make_expense(
        tenant_a,
        supplier="Hurtownia",
        description="rękawiczki nitrylowe",
        date=date(2026, 11, 30),
        category=category(tenant_a, "Środki czystości"),
    )
    make_expense(tenant_a, supplier="Archiwum", date=date(2026, 11, 15), is_archived=True)
    make_expense(tenant_a, supplier="Październik", date=date(2026, 10, 31))


def test_the_list_is_newest_first(owner, november):
    assert listed(owner, is_archived="false") == ["Hurtownia", "Orlen", "Wspólnota", "Październik"]


@pytest.mark.parametrize(
    "params, suppliers",
    [
        (
            {"date_after": "2026-11-01", "date_before": "2026-11-30"},
            ["Hurtownia", "Orlen", "Wspólnota"],
        ),
        ({"payment_method": "transfer"}, ["Wspólnota"]),
        ({"search": "NITRYL"}, ["Hurtownia"]),
        ({"search": "internetowa"}, ["Orlen"]),
        ({"is_archived": "true"}, ["Archiwum"]),
    ],
)
def test_expenses_can_be_filtered(owner, november, params, suppliers):
    assert listed(owner, **({"is_archived": "false"} | params)) == suppliers


def test_expenses_can_be_filtered_by_group_and_category(owner, tenant_a, november):
    marketing = category(tenant_a, "Strona internetowa")

    assert listed(owner, group=marketing.group_id) == ["Orlen"]
    assert listed(owner, category=category(tenant_a, "Środki czystości").pk) == ["Hurtownia"]


def test_the_summary_uses_the_same_filters(owner, november):
    url = reverse("expense-summary")
    month = {"date_after": "2026-11-01", "date_before": "2026-11-30", "is_archived": "false"}

    assert owner.get(url, month).json() == {
        "count": 3,
        "gross_total": "250.50",
        "vat_total": "9.44",
    }
    assert owner.get(url, {"date_after": "2027-01-01"}).json() == {
        "count": 0,
        "gross_total": "0.00",
        "vat_total": "0.00",
    }


def test_other_businesses_expenses_are_not_counted(owner, tenant_b, november):
    make_expense(tenant_b, supplier="Obcy")

    assert owner.get(reverse("expense-summary")).json()["count"] == 5


# --- Supplier suggestions ----------------------------------------------------------------------


def test_suppliers_come_with_their_last_category_payment_method_and_vat(owner, tenant_a, tenant_b):
    make_expense(tenant_a, supplier="orlen", date=date(2026, 10, 1), payment_method="cash")
    make_expense(
        tenant_a,
        supplier="Orlen",
        date=date(2026, 11, 1),
        payment_method="blik",
        vat_rate="23",
        net_amount=Decimal("81.30"),
        category=category(tenant_a, "Narzędzia i sprzęt"),
    )
    make_expense(tenant_a, supplier="Wspólnota", date=date(2026, 9, 1))
    make_expense(tenant_a, supplier="Stary", date=date(2026, 12, 1), is_archived=True)
    make_expense(tenant_a, supplier="")
    make_expense(tenant_b, supplier="Obcy")

    response = owner.get(reverse("expense-suppliers"))

    assert response.json() == [
        {
            "name": "Orlen",
            "category": category(tenant_a, "Narzędzia i sprzęt").pk,
            "payment_method": "blik",
            "vat_rate": "23",
        },
        {
            "name": "Wspólnota",
            "category": category(tenant_a).pk,
            "payment_method": "card",
            "vat_rate": "",
        },
    ]
    assert [
        row["name"] for row in owner.get(reverse("expense-suppliers"), {"search": "wsp"}).json()
    ] == ["Wspólnota"]


def test_a_new_expense_starts_with_the_last_vat_rate_and_recent_categories(
    owner, tenant_a, tenant_b
):
    url = reverse("expense-form-defaults")
    assert owner.get(url).json() == {"vat_rate": "", "recent_categories": []}

    names = [
        "Czynsz za wynajem",
        "Środki czystości",
        "Narzędzia i sprzęt",
        "Strona internetowa",
        "Księgowość",
        "Woda",
    ]
    used = [category(tenant_a, name) for name in names]
    for item in used:
        make_expense(tenant_a, category=item, vat_rate="8", net_amount=Decimal("92.59"))
    make_expense(tenant_a, category=used[1], vat_rate="23", net_amount=Decimal("81.30"))
    make_expense(tenant_a, category=used[2], is_archived=True)
    rent = RecurringExpense.objects.create(
        tenant=tenant_a,
        name="Czynsz",
        category=used[3],
        gross_amount=Decimal("3000.00"),
        payment_method="transfer",
        frequency="monthly",
        first_due_date=date(2026, 11, 10),
    )
    RecurringExpenseOccurrence.objects.create(
        tenant=tenant_a,
        recurring_expense=rent,
        due_date=date(2026, 11, 10),
        status="confirmed",
        expense=make_expense(tenant_a, category=used[3]),
    )
    make_expense(tenant_b, vat_rate="other", net_amount=Decimal("50.00"))
    used[5].is_archived = True
    used[5].save()

    assert owner.get(url).json() == {
        "vat_rate": "23",
        "recent_categories": [item.pk for item in (used[1], used[4], used[3], used[2], used[0])],
    }


# --- Bulk actions ------------------------------------------------------------------------------


def bulk(client, **data):
    return client.post(reverse("expense-bulk"), data, format="json")


def test_bulk_archive_and_restore(owner, tenant_a):
    first, second = make_expense(tenant_a), make_expense(tenant_a, is_archived=True)

    assert bulk(owner, ids=[first.pk, second.pk], action="archive").status_code == 204
    assert set(Expense.objects.values_list("is_archived", flat=True)) == {True}
    assert bulk(owner, ids=[first.pk, second.pk], action="restore").status_code == 204
    assert set(Expense.objects.values_list("is_archived", flat=True)) == {False}
    assert [
        entry["action"]
        for entry in owner.get(reverse("expense-history", kwargs={"pk": first.pk})).json()
    ] == ["changed", "changed", "created"]


def test_bulk_category_change(owner, tenant_a):
    expenses = [make_expense(tenant_a), make_expense(tenant_a)]
    tools = category(tenant_a, "Narzędzia i sprzęt")

    response = bulk(owner, ids=[e.pk for e in expenses], action="set_category", category=tools.pk)

    assert response.status_code == 204
    assert set(Expense.objects.values_list("category", flat=True)) == {tools.pk}


@pytest.mark.parametrize("problem", ["no-category", "archived-category", "foreign-category"])
def test_bulk_category_change_needs_a_selectable_category(owner, tenant_a, tenant_b, problem):
    expense = make_expense(tenant_a)
    chosen = category(tenant_b if problem == "foreign-category" else tenant_a, "Narzędzia i sprzęt")
    chosen.is_archived = problem == "archived-category"
    chosen.save()
    data = {} if problem == "no-category" else {"category": chosen.pk}

    response = bulk(owner, ids=[expense.pk], action="set_category", **data)

    assert response.status_code == 400
    assert "category" in response.json()


def test_bulk_actions_change_nothing_when_an_id_is_not_found(owner, tenant_a, tenant_b):
    own, foreign = make_expense(tenant_a), make_expense(tenant_b)

    response = bulk(owner, ids=[own.pk, foreign.pk], action="archive")

    assert response.status_code == 400
    assert response.json() == {"ids": ["Niektóre koszty nie istnieją."]}
    assert not Expense.objects.filter(is_archived=True).exists()
