from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from core.models import Perm, Role
from finance.defaults import default_expense_groups
from finance.models import CashDayClose, Expense, Revenue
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
        "Sprzedaż voucherów",
        "Karnety",
    ]
    assert [row["name"] for row in data["categories"]] == [
        name for group in default_expense_groups() for name in group.get("cash_desk", [])
    ]
    assert data["categories"][0]["group_name"] == "Utrzymanie lokalu"
    assert data["people"] == [{"id": anna.pk, "name": "Anna Nowak"}]


def test_people_without_cash_desk_cannot_use_it(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_OWN_SCHEDULE])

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


CLOSES = "cash-day-close-list"


def close_day(client, **fields):
    data = {"counted_cash": "0.00", "left_cash": "0.00"} | fields
    return client.post(reverse(CLOSES), data, format="json")


def test_the_front_desk_closes_the_first_day_with_the_opening_cash(front_desk, tenant_a, anna):
    add_payment(front_desk, tenant_a, gross_amount="100.00", payment_method="cash")
    add_payment(front_desk, tenant_a, gross_amount="200.00", payment_method="card")
    add_expense(front_desk, tenant_a, gross_amount="30.00")
    assert day(front_desk).json()["opening_cash"] is None
    assert day(front_desk).json()["expected_cash"] is None

    response = close_day(
        front_desk,
        opening_cash="500.00",
        counted_cash="565.00",
        left_cash="400.00",
        staff_member=anna.pk,
        note="Brak 5 zł",
    )

    assert response.status_code == 201
    close = response.json()
    assert close["date"] == "2026-12-10"
    assert close["opening_cash"] == "500.00"
    assert close["expected_cash"] == "570.00"
    assert close["difference"] == "-5.00"
    assert close["taken_out"] == "165.00"
    assert close["staff_member_name"] == "Anna Nowak"
    data = day(front_desk).json()
    assert data["close"]["id"] == close["id"]
    assert data["editable"] is False
    assert data["opening_cash"] == "500.00"
    assert data["expected_cash"] == "570.00"


def test_the_first_close_needs_the_opening_cash(front_desk):
    response = close_day(front_desk)

    assert response.status_code == 400
    assert response.json() == {
        "opening_cash": ["Wpisz, ile gotówki było w kasie na początku dnia."]
    }


def test_the_day_starts_with_the_cash_left_also_after_days_nobody_closed(owner, tenant_a):
    close_day(
        owner, date="2026-12-07", opening_cash="0.00", counted_cash="300.00", left_cash="250.00"
    )
    december_8 = date(2026, 12, 8)
    make_revenue(tenant_a, date=december_8, payment_method="cash", gross_amount="100.00")
    make_expense(
        tenant_a, date=december_8, payment_method="cash", from_cash_box=True, gross_amount="20.00"
    )
    # Not cash in the box: a card payment, an archived payment, an expense paid from elsewhere.
    make_revenue(tenant_a, date=december_8, payment_method="card")
    make_revenue(tenant_a, date=december_8, payment_method="cash", is_archived=True)
    make_expense(tenant_a, date=december_8, payment_method="cash")
    add_payment(owner, tenant_a, gross_amount="50.00", payment_method="cash")

    data = day(owner).json()
    response = close_day(owner, counted_cash="380.00", left_cash="300.00")
    sent_opening = close_day(owner, date="2026-12-11", opening_cash="10.00")

    assert data["opening_cash"] == "330.00"
    assert data["expected_cash"] == "380.00"
    assert response.json()["opening_cash"] == "330.00"
    assert response.json()["difference"] == "0.00"
    assert sent_opening.json() == {
        "opening_cash": ["Gotówka na początek dnia wynika z ostatniego zamknięcia."]
    }
    assert day(owner, date(2026, 12, 11)).json()["opening_cash"] == "300.00"


def test_a_closed_day_cannot_be_changed_at_the_cash_desk(front_desk, owner, tenant_a):
    payment = Revenue.objects.get(pk=add_payment(front_desk, tenant_a).json()["id"])
    expense = Expense.objects.get(pk=add_expense(front_desk, tenant_a).json()["id"])
    close_day(front_desk, opening_cash="0.00", counted_cash="90.00")
    closed = {"non_field_errors": ["Ten dzień jest zamknięty."]}

    assert add_payment(front_desk, tenant_a).json() == closed
    assert add_expense(owner, tenant_a).json() == closed
    for client in (front_desk, owner):
        response = client.patch(
            detail("cash-desk-payment", payment), {"is_archived": True}, format="json"
        )
        assert response.json() == closed
        response = client.patch(
            detail("cash-desk-expense", expense), {"gross_amount": "1.00"}, format="json"
        )
        assert response.json() == closed
    assert close_day(front_desk, counted_cash="90.00").json() == {
        "date": ["Ten dzień jest już zamknięty."]
    }
    response = owner.patch(
        detail("cash-desk-payment", payment), {"date": "2026-12-11"}, format="json"
    )
    assert response.json() == closed


def test_a_reopened_first_day_keeps_the_opening_cash(front_desk, owner, tenant_a):
    assert day(front_desk).json()["opening_cash_editable"] is True
    close = close_day(front_desk, opening_cash="500.00", counted_cash="500.00").json()
    assert day(front_desk).json()["opening_cash_editable"] is False
    owner.post(reverse("cash-day-close-reopen", kwargs={"pk": close["id"]}))

    data = day(front_desk).json()
    again = close_day(front_desk, counted_cash="500.00")

    assert (data["opening_cash"], data["opening_cash_editable"]) == ("500.00", True)
    assert data["expected_cash"] == "500.00"
    assert again.status_code == 201
    assert again.json()["opening_cash"] == "500.00"


def test_the_opening_cash_of_a_reopened_first_day_can_be_corrected(front_desk, owner):
    for amount in ("500.00", "450.00"):
        close = close_day(front_desk, opening_cash=amount, counted_cash="500.00")
        assert close.status_code == 201
        owner.post(reverse("cash-day-close-reopen", kwargs={"pk": close.json()["id"]}))

    assert day(front_desk).json()["opening_cash"] == "450.00"


def test_a_reopened_day_of_another_salon_says_nothing(front_desk, owner, tenant_b):
    CashDayClose.objects.create(
        tenant=tenant_b,
        date=TODAY,
        opening_cash=Decimal(70),
        expected_cash=Decimal(70),
        counted_cash=Decimal(70),
        is_archived=True,
    )

    assert day(front_desk).json()["opening_cash"] is None


def test_the_owner_reopens_a_closed_day(front_desk, owner, tenant_a):
    close = close_day(front_desk, opening_cash="0.00").json()
    reopen = reverse("cash-day-close-reopen", kwargs={"pk": close["id"]})

    assert front_desk.post(reopen).status_code == 403
    assert owner.post(reopen).status_code == 204

    data = day(front_desk).json()
    assert data["close"] is None
    assert data["editable"] is True
    assert add_payment(front_desk, tenant_a).status_code == 201
    response = close_day(front_desk, opening_cash="0.00", counted_cash="120.00")
    assert response.status_code == 201
    assert response.json()["expected_cash"] == "120.00"


def test_no_more_cash_can_be_left_than_was_counted(front_desk):
    response = close_day(front_desk, opening_cash="0.00", counted_cash="50.00", left_cash="60.00")

    assert response.json() == {"left_cash": ["Nie można zostawić więcej gotówki, niż policzono."]}


def test_the_front_desk_closes_only_today(front_desk):
    response = close_day(front_desk, date="2026-12-09", opening_cash="0.00")

    assert response.json() == {"date": ["W kasie można wpisywać tylko dzisiejsze wpisy."]}


def test_people_who_see_finance_see_the_history_of_closes(
    front_desk, owner, api_client_for, tenant_a
):
    close_day(owner, date="2026-11-30", opening_cash="0.00")
    reopened = close_day(owner, date="2026-12-01").json()
    owner.post(reverse("cash-day-close-reopen", kwargs={"pk": reopened["id"]}))
    kept = close_day(owner, date="2026-12-01", counted_cash="10.00").json()
    staff = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_OWN_SCHEDULE])

    response = owner.get(
        reverse(CLOSES),
        {"date_after": "2026-12-01", "date_before": "2026-12-31", "is_archived": "false"},
    )

    assert [row["id"] for row in response.json()] == [kept["id"]]
    assert front_desk.get(reverse(CLOSES)).status_code == 403
    assert close_day(staff, opening_cash="0.00").status_code == 403
