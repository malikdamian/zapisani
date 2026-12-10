from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from core.models import Role
from finance.defaults import default_expense_groups
from finance.models import Expense, Revenue
from staff.models import StaffMember

from .helpers import category, make_expense, make_revenue, revenue_source

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 10)
YESTERDAY = date(2026, 12, 9)
DAY = "cash-desk-day"
PAYMENTS = "cash-desk-payment-list"
EXPENSES = "cash-desk-expense-list"
CLEANING = "Środki czystości"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 32


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr("finance.cash_desk_api.tenant_today", lambda tenant: TODAY)


@pytest.fixture
def front_desk(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.RECEPTION)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def anna(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Anna", last_name="Nowak")


def day(client, on=None):
    return client.get(reverse(DAY), {"date": on.isoformat()} if on else {})


def add_payment(client, tenant, **fields):
    data = {
        "gross_amount": "120.00",
        "payment_method": "cash",
        "source": revenue_source(tenant).pk,
    } | fields
    return client.post(reverse(PAYMENTS), data, format="json")


def add_expense(client, tenant, **fields):
    data = {"gross_amount": "30.00", "category": category(tenant, CLEANING).pk} | fields
    return client.post(reverse(EXPENSES), data, format="json")


def detail(name, item, action=None):
    return reverse(f"{name}-{action or 'detail'}", kwargs={"pk": item.pk})


def test_the_front_desk_records_a_payment_for_today(front_desk, tenant_a, anna):
    response = add_payment(
        front_desk, tenant_a, payment_method="card", staff_member=anna.pk, note="Manicure"
    )

    assert response.status_code == 201
    payment = Revenue.objects.get(pk=response.json()["id"])
    assert payment.date == TODAY
    assert payment.created_by == front_desk.user
    assert payment.staff_member == anna
    row = day(front_desk).json()["payments"][0]
    assert row["source_name"] == "Zabiegi"
    assert row["staff_member_name"] == "Anna Nowak"
    assert row["note"] == "Manicure"


def test_a_payment_needs_a_payment_method(front_desk, tenant_a):
    response = add_payment(front_desk, tenant_a, payment_method="")

    assert response.status_code == 400
    assert "payment_method" in response.json()


def test_the_front_desk_records_an_expense_paid_from_the_cash_box(front_desk, tenant_a, anna):
    response = add_expense(
        front_desk, tenant_a, supplier="Kurier", staff_member=anna.pk, description="Paczka"
    )

    assert response.status_code == 201
    expense = Expense.objects.get(pk=response.json()["id"])
    assert (expense.date, expense.payment_method, expense.from_cash_box) == (TODAY, "cash", True)
    assert (expense.vat_rate, expense.net_amount) == ("", None)
    assert expense.created_by == front_desk.user
    row = day(front_desk).json()["expenses"][0]
    assert (row["category_name"], row["staff_member_name"]) == (CLEANING, "Anna Nowak")


def test_the_day_adds_up_payments_and_the_cash_left_in_the_box(front_desk, tenant_a):
    add_payment(front_desk, tenant_a, gross_amount="100.00", payment_method="cash")
    add_payment(front_desk, tenant_a, gross_amount="50.00", payment_method="cash")
    add_payment(front_desk, tenant_a, gross_amount="200.00", payment_method="card")
    add_payment(front_desk, tenant_a, gross_amount="80.00", payment_method="blik")
    add_expense(front_desk, tenant_a, gross_amount="30.00")
    # Not part of the day at the cash desk: a whole month, a card expense, an archived entry.
    make_revenue(tenant_a, date=date(2026, 12, 1), is_whole_month=True, payment_method="cash")
    make_expense(tenant_a, date=TODAY, payment_method="cash")
    make_revenue(tenant_a, date=TODAY, payment_method="cash", is_archived=True)

    data = day(front_desk).json()

    assert data["date"] == "2026-12-10"
    assert data["editable"] is True
    assert len(data["payments"]) == 4
    assert len(data["expenses"]) == 1
    assert data["payments_total"] == "430.00"
    assert data["payment_methods"] == [
        {"payment_method": "cash", "count": 2, "gross_total": "150.00"},
        {"payment_method": "card", "count": 1, "gross_total": "200.00"},
        {"payment_method": "blik", "count": 1, "gross_total": "80.00"},
    ]
    assert data["expenses_total"] == "30.00"
    assert data["cash_change"] == "120.00"


def test_only_categories_available_at_the_cash_desk_can_be_used(front_desk, tenant_a):
    rent = add_expense(front_desk, tenant_a, category=category(tenant_a).pk)
    cleaning = category(tenant_a, CLEANING)
    cleaning.is_archived = True
    cleaning.save()
    archived = add_expense(front_desk, tenant_a)

    for response in (rent, archived):
        assert response.status_code == 400
        assert response.json() == {"category": ["Ta kategoria nie jest dostępna w kasie."]}


def test_inactive_people_cannot_be_chosen(front_desk, tenant_a, anna):
    anna.is_active = False
    anna.save()

    response = add_payment(front_desk, tenant_a, staff_member=anna.pk)

    assert response.json() == {"staff_member": ["Ta osoba jest już nieaktywna."]}


def test_the_front_desk_sees_and_changes_only_today(front_desk, tenant_a):
    yesterday = make_revenue(tenant_a, date=YESTERDAY, payment_method="cash")
    old_expense = make_expense(tenant_a, date=YESTERDAY, payment_method="cash", from_cash_box=True)
    payment = Revenue.objects.get(pk=add_payment(front_desk, tenant_a).json()["id"])

    assert day(front_desk, YESTERDAY).status_code == 403
    assert add_payment(front_desk, tenant_a, date="2026-12-09").json() == {
        "date": ["W kasie można wpisywać tylko dzisiejsze wpisy."]
    }
    for name, entry in [("cash-desk-payment", yesterday), ("cash-desk-expense", old_expense)]:
        response = front_desk.patch(detail(name, entry), {"note": "x"}, format="json")
        assert response.status_code == 404
    response = front_desk.patch(
        detail("cash-desk-payment", payment), {"date": "2026-12-09"}, format="json"
    )
    assert response.status_code == 400

    response = front_desk.patch(
        detail("cash-desk-payment", payment), {"gross_amount": "150.00"}, format="json"
    )
    assert response.status_code == 200
    front_desk.patch(detail("cash-desk-payment", payment), {"is_archived": True}, format="json")
    assert day(front_desk).json()["payments"] == []


def test_the_owner_sees_and_changes_any_day(owner, tenant_a):
    payment = make_revenue(tenant_a, date=YESTERDAY, payment_method="card")

    data = day(owner, YESTERDAY).json()
    response = owner.patch(
        detail("cash-desk-payment", payment), {"gross_amount": "90.00"}, format="json"
    )

    assert [row["id"] for row in data["payments"]] == [payment.pk]
    assert data["editable"] is True
    assert response.status_code == 200
    assert add_payment(owner, tenant_a, date="2026-12-09").status_code == 201


def test_someone_who_only_sees_finance_cannot_change_other_days(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=["cash_desk", "view_finance"])
    payment = make_revenue(tenant_a, date=YESTERDAY, payment_method="card")

    assert day(client, YESTERDAY).json()["editable"] is False
    response = client.patch(detail("cash-desk-payment", payment), {"note": "x"}, format="json")
    assert response.status_code == 404


def test_a_receipt_photo_is_added_to_an_expense(front_desk, tenant_a):
    expense = Expense.objects.get(pk=add_expense(front_desk, tenant_a).json()["id"])
    file = SimpleUploadedFile("paragon.jpg", JPEG, content_type="image/jpeg")

    response = front_desk.post(
        detail("cash-desk-expense", expense, "attachments"), {"file": file}, format="multipart"
    )

    assert response.status_code == 201
    assert response.json()["content_type"] == "image/jpeg"
    assert day(front_desk).json()["expenses"][0]["attachment_count"] == 1


def test_the_forms_offer_active_sources_open_categories_and_active_people(
    front_desk, tenant_a, anna
):
    StaffMember.objects.create(tenant=tenant_a, first_name="Ewa", is_active=False)

    data = front_desk.get(reverse("cash-desk-form-options")).json()

    assert [row["name"] for row in data["sources"]] == [
        "Zabiegi",
        "Szkolenia",
        "Sprzedaż kosmetyków",
    ]
    assert [row["name"] for row in data["categories"]] == [
        name for group in default_expense_groups() for name in group.get("cash_desk", [])
    ]
    assert data["categories"][0]["group_name"] == "Utrzymanie lokalu"
    assert data["people"] == [{"id": anna.pk, "name": "Anna Nowak"}]


def test_staff_cannot_use_the_cash_desk_by_default(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.STAFF)

    assert day(client).status_code == 403
    assert client.get(reverse("cash-desk-form-options")).status_code == 403
    assert add_payment(client, tenant_a).status_code == 403
    assert add_expense(client, tenant_a).status_code == 403


def test_the_front_desk_never_gets_the_rest_of_finance(front_desk):
    for name in [
        "revenue-list",
        "expense-list",
        "staffcost-list",
        "expensegroup-list",
        "recurringexpense-list",
        "finance-dashboard-summary",
    ]:
        assert front_desk.get(reverse(name)).status_code == 403, name


def test_the_cash_box_is_only_for_cash(owner, tenant_a):
    expense = make_expense(tenant_a, payment_method="cash", from_cash_box=True)
    url = reverse("expense-detail", kwargs={"pk": expense.pk})

    rejected = owner.patch(url, {"payment_method": "card", "from_cash_box": True}, format="json")
    card = owner.patch(url, {"payment_method": "card"}, format="json")

    assert rejected.json() == {"from_cash_box": ["Z kasy można płacić tylko gotówką."]}
    assert card.status_code == 200
    expense.refresh_from_db()
    assert expense.from_cash_box is False


def test_the_owner_opens_a_category_at_the_cash_desk(owner, tenant_a):
    rent = category(tenant_a)
    url = reverse("expensecategory-detail", kwargs={"pk": rent.pk})

    response = owner.patch(url, {"at_cash_desk": True}, format="json")

    assert response.json()["at_cash_desk"] is True
    assert category(tenant_a, CLEANING).at_cash_desk is True
