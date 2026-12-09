import csv
import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from core.models import Perm, Role
from finance.models import ExpenseCategory, RevenueSource, StaffCost
from staff.models import StaffMember

from .helpers import category, make_expense, make_revenue, revenue_source

pytestmark = pytest.mark.django_db

EXPENSES = "expense-export"
REVENUE = "revenue-export"
YEAR = "finance-dashboard-year-summary"
NOVEMBER = {"date_after": "2026-11-01", "date_before": "2026-11-30"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def sheet_rows(response):
    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    return [list(row) for row in sheet.iter_rows(values_only=True)]


def csv_rows(response):
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))


def file_name(response):
    return response["Content-Disposition"].removeprefix("attachment; filename=").strip('"')


# --- Expenses ----------------------------------------------------------------------------------


@pytest.fixture
def expenses(tenant_a, tenant_b, owner):
    make_expense(
        tenant_a,
        date=date(2026, 11, 15),
        gross_amount=Decimal("123.00"),
        net_amount=Decimal("100.00"),
        vat_rate="23",
        category=category(tenant_a, "Prąd"),
        supplier="Tauron",
        description="Faktura za październik",
        created_by=owner.user,
    )
    make_expense(tenant_a, date=date(2026, 11, 2), gross_amount=Decimal("3000.00"))
    make_expense(tenant_a, date=date(2026, 11, 20), is_archived=True, supplier="Archiwalny")
    make_expense(tenant_a, date=date(2026, 12, 1), supplier="Grudzień")
    make_expense(tenant_b, date=date(2026, 11, 3), supplier="Inny salon")


def test_expenses_export_the_filtered_list_as_xlsx(owner, expenses):
    response = owner.get(reverse(EXPENSES), NOVEMBER | {"is_archived": "false"})

    assert response.status_code == 200
    assert response["Content-Type"] == XLSX
    assert file_name(response) == "koszty-2026-11.xlsx"
    header, first, second, total = sheet_rows(response)
    assert header == [
        "Data",
        "Grupa",
        "Kategoria",
        "Dostawca",
        "Opis",
        "Forma płatności",
        "Stawka VAT",
        "Kwota netto",
        "VAT",
        "Kwota brutto",
        "Dodał(a)",
    ]
    assert first[:4] == [datetime(2026, 11, 2), "Utrzymanie lokalu", "Czynsz za wynajem", None]
    assert first[7:10] == [None, None, 3000]
    assert second == [
        datetime(2026, 11, 15),
        "Utrzymanie lokalu",
        "Prąd",
        "Tauron",
        "Faktura za październik",
        "Karta",
        "23%",
        100,
        23,
        123,
        owner.user.get_full_name() or owner.user.email,
    ]
    assert total[0] == "Razem"
    assert total[7:10] == [100, 23, 3123]


def test_expenses_export_amounts_as_numbers_and_dates_as_dates(owner, expenses):
    response = owner.get(reverse(EXPENSES), NOVEMBER | {"is_archived": "false"})

    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    assert sheet["A2"].is_date
    assert sheet["A2"].number_format == "dd.mm.yyyy"
    assert isinstance(sheet["J2"].value, int | float)
    assert sheet["J2"].number_format == "#,##0.00"
    assert sheet.freeze_panes == "A2"


def test_expenses_export_as_csv_for_polish_excel(owner, expenses):
    response = owner.get(reverse(EXPENSES), NOVEMBER | {"is_archived": "false", "file_type": "csv"})

    assert response.status_code == 200
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert file_name(response) == "koszty-2026-11.csv"
    assert response.content.startswith("﻿".encode())
    header, first, second = csv_rows(response)
    assert header[0] == "Data"
    assert first[0] == "2026-11-02"
    assert second[7:10] == ["100,00", "23,00", "123,00"]


def test_csv_does_not_run_text_as_a_formula(owner, tenant_a):
    make_expense(tenant_a, supplier='=HYPERLINK("http://example.com")', description="-5")

    response = owner.get(reverse(EXPENSES), {"file_type": "csv"})

    row = csv_rows(response)[1]
    assert row[3] == '\'=HYPERLINK("http://example.com")'
    assert row[4] == "'-5"


def test_xlsx_keeps_text_that_looks_like_a_formula_as_text(owner, tenant_a):
    make_expense(tenant_a, supplier="=1+1")

    sheet = load_workbook(io.BytesIO(owner.get(reverse(EXPENSES)).content)).worksheets[0]

    assert sheet["D2"].value == "=1+1"
    assert sheet["D2"].data_type == "s"


def test_expenses_export_only_this_business(owner, expenses):
    rows = sheet_rows(owner.get(reverse(EXPENSES)))

    suppliers = [row[3] for row in rows[1:-1]]
    assert "Inny salon" not in suppliers
    assert {"Archiwalny", "Grudzień", "Tauron"} <= set(suppliers)


def test_expenses_export_follows_the_category_filter(owner, expenses, tenant_a):
    prad = category(tenant_a, "Prąd")

    rows = sheet_rows(owner.get(reverse(EXPENSES), {"category": prad.pk}))

    assert [row[2] for row in rows[1:-1]] == ["Prąd"]


def test_an_empty_export_has_only_the_header(owner):
    rows = sheet_rows(owner.get(reverse(EXPENSES), NOVEMBER))

    assert len(rows) == 1


@pytest.mark.parametrize(
    "query, name",
    [
        ({}, "koszty.xlsx"),
        ({"date_after": "2026-01-01", "date_before": "2026-12-31"}, "koszty-2026-01-2026-12.xlsx"),
        ({"date_after": "2026-02-01", "date_before": "2026-02-28"}, "koszty-2026-02.xlsx"),
        (
            {"date_after": "2026-11-05", "date_before": "2026-11-20"},
            "koszty-2026-11-05-2026-11-20.xlsx",
        ),
    ],
)
def test_the_file_is_named_after_its_dates(owner, query, name):
    assert file_name(owner.get(reverse(EXPENSES), query)) == name


def test_an_unknown_file_type_is_rejected(owner):
    response = owner.get(reverse(EXPENSES), {"file_type": "pdf"})

    assert response.status_code == 400
    assert "file_type" in response.json()


# --- Revenue -----------------------------------------------------------------------------------


def test_revenue_exports_the_filtered_list(owner, tenant_a, tenant_b):
    make_revenue(tenant_a, date=date(2026, 11, 1), is_whole_month=True, gross_amount=Decimal(18000))
    make_revenue(
        tenant_a,
        date=date(2026, 11, 20),
        source=revenue_source(tenant_a, "Sprzedaż kosmetyków"),
        gross_amount=Decimal(300),
        purchase_cost=Decimal(180),
        payment_method="cash",
        note="Krem",
    )
    make_revenue(tenant_a, date=date(2026, 10, 31))
    make_revenue(tenant_b, date=date(2026, 11, 3))

    response = owner.get(reverse(REVENUE), NOVEMBER)

    assert response.status_code == 200
    assert file_name(response) == "przychody-2026-11.xlsx"
    header, whole_month, sale, total = sheet_rows(response)
    assert header == [
        "Data",
        "Cały miesiąc",
        "Źródło",
        "Kwota brutto",
        "Koszt zakupu",
        "Marża",
        "Forma płatności",
        "Notatka",
        "Dodał(a)",
    ]
    assert whole_month[:6] == [datetime(2026, 11, 1), "Tak", "Zabiegi", 18000, None, None]
    assert sale[:8] == [
        datetime(2026, 11, 20),
        None,
        "Sprzedaż kosmetyków",
        300,
        180,
        120,
        "Gotówka",
        "Krem",
    ]
    assert total[0] == "Razem"
    assert total[3:6] == [18300, 180, 120]


def test_revenue_exports_csv(owner, tenant_a):
    make_revenue(tenant_a, gross_amount=Decimal("1234.50"))

    response = owner.get(reverse(REVENUE), {"file_type": "csv"})

    assert file_name(response) == "przychody.csv"
    assert csv_rows(response)[1][3] == "1234,50"


# --- Yearly summary ----------------------------------------------------------------------------


def staff_cost(tenant, month, amount) -> StaffCost:
    person, _ = StaffMember.objects.get_or_create(tenant=tenant, first_name="Anna")
    return StaffCost.objects.create(
        tenant=tenant, staff_member=person, month=month, base_salary=Decimal(amount)
    )


@pytest.fixture
def year(tenant_a, tenant_b):
    make_revenue(tenant_a, date=date(2026, 1, 1), is_whole_month=True, gross_amount=Decimal(10000))
    make_revenue(tenant_a, date=date(2026, 11, 1), is_whole_month=True, gross_amount=Decimal(18000))
    make_revenue(
        tenant_a,
        date=date(2026, 11, 20),
        source=revenue_source(tenant_a, "Sprzedaż kosmetyków"),
        gross_amount=Decimal(300),
    )
    make_revenue(tenant_a, date=date(2026, 11, 21), gross_amount=Decimal(999), is_archived=True)
    make_revenue(tenant_a, date=date(2025, 12, 31), gross_amount=Decimal(777))
    make_expense(tenant_a, date=date(2026, 1, 10), gross_amount=Decimal(3000))
    make_expense(
        tenant_a,
        date=date(2026, 11, 15),
        gross_amount=Decimal(400),
        category=category(tenant_a, "Prąd"),
    )
    make_expense(tenant_a, date=date(2026, 11, 16), gross_amount=Decimal(555), is_archived=True)
    staff_cost(tenant_a, date(2026, 11, 1), 5000)
    make_revenue(tenant_b, date=date(2026, 11, 2), gross_amount=Decimal(4444))
    make_expense(tenant_b, date=date(2026, 11, 2), gross_amount=Decimal(4444))


def by_label(rows):
    return {row[0]: row[1:] for row in rows if row[0]}


def test_the_year_summary_has_months_in_columns(owner, year):
    response = owner.get(reverse(YEAR), {"year": 2026})

    assert response.status_code == 200
    assert response["Content-Type"] == XLSX
    assert file_name(response) == "podsumowanie-2026.xlsx"
    rows = sheet_rows(response)
    assert rows[0] == [
        None,
        "Styczeń",
        "Luty",
        "Marzec",
        "Kwiecień",
        "Maj",
        "Czerwiec",
        "Lipiec",
        "Sierpień",
        "Wrzesień",
        "Październik",
        "Listopad",
        "Grudzień",
        "Razem",
    ]
    values = by_label(rows)
    assert values["Zabiegi"] == [10000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 18000, 0, 28000]
    assert values["Sprzedaż kosmetyków"][10] == 300
    assert values["Przychody razem"][-1] == 28300
    assert values["Utrzymanie lokalu"][0] == 3000
    assert values["Utrzymanie lokalu"][10] == 400
    assert values["Czynsz za wynajem"][-1] == 3000
    assert values["Pracownicy"][10] == 5000
    assert values["Koszty razem"][-1] == 8400
    assert values["Zostaje"][10] == 18300 - 5400
    assert values["Zostaje"][-1] == 28300 - 8400
    assert values["Marża"][-1] == pytest.approx(0.703, abs=0.001)
    assert values["Marża"][1] is None


def test_the_year_summary_lists_sources_groups_and_categories_in_order(owner, year, tenant_a):
    labels = [row[0] for row in sheet_rows(owner.get(reverse(YEAR), {"year": 2026}))]

    sources = list(RevenueSource.objects.filter(tenant=tenant_a).values_list("name", flat=True))
    assert labels[1] == "Przychody"
    assert labels[labels.index("Przychody razem") + 1 : labels.index("Koszty") + 1] == [
        None,
        "Koszty",
    ]
    assert labels[labels.index("Koszty razem") + 1 :] == [None, "Zostaje", "Marża"]
    start = labels.index("Przychody") + 1
    assert labels[start : start + len(sources)] == sources
    groups = [
        label
        for label in labels
        if label
        in {"Utrzymanie lokalu", "Akcesoria do pracy", "Marketing", "Administracja", "Pracownicy"}
    ]
    assert groups == [
        "Utrzymanie lokalu",
        "Akcesoria do pracy",
        "Marketing",
        "Administracja",
        "Pracownicy",
    ]
    rent = ExpenseCategory.objects.get(tenant=tenant_a, name="Czynsz za wynajem")
    assert labels.index(rent.name) == labels.index("Utrzymanie lokalu") + 1


def test_the_year_summary_shows_categories_without_amounts(owner, year):
    values = by_label(sheet_rows(owner.get(reverse(YEAR), {"year": 2026})))

    assert values["Strona internetowa"] == [0] * 13


def test_the_year_summary_hides_archived_items_without_amounts(owner, year, tenant_a):
    for item in (
        category(tenant_a, "Strona internetowa"),
        category(tenant_a, "Prąd"),
        revenue_source(tenant_a, "Szkolenia"),
    ):
        item.is_archived = True
        item.save()

    labels = [row[0] for row in sheet_rows(owner.get(reverse(YEAR), {"year": 2026}))]

    assert "Strona internetowa" not in labels
    assert "Szkolenia" not in labels
    assert "Prąd" in labels


def test_the_year_summary_counts_like_the_dashboard(owner, year):
    values = by_label(sheet_rows(owner.get(reverse(YEAR), {"year": 2026})))
    dashboard = owner.get(
        reverse("finance-dashboard-summary"), {"start": "2026-01", "end": "2026-12"}
    )

    totals = dashboard.json()["totals"]
    assert Decimal(str(values["Przychody razem"][-1])) == Decimal(totals["revenue"])
    assert Decimal(str(values["Koszty razem"][-1])) == Decimal(totals["expenses"])
    assert Decimal(str(values["Zostaje"][-1])) == Decimal(totals["profit"])


def test_the_year_summary_leaves_out_pay_without_view_all_earnings(api_client_for, tenant_a, year):
    client = api_client_for(
        tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_FINANCE, Perm.EXPORT_DATA]
    )

    rows = sheet_rows(client.get(reverse(YEAR), {"year": 2026}))

    values = by_label(rows)
    assert rows[1][0] == "Bez kosztów pracowników: nie masz dostępu do wynagrodzeń."
    assert "Pracownicy" not in values
    assert values["Koszty razem"][-1] == 3400


@pytest.mark.parametrize("year_value", ["", "abc", "1999", "2101"])
def test_the_year_summary_needs_a_valid_year(owner, year_value):
    response = owner.get(reverse(YEAR), {"year": year_value})

    assert response.status_code == 400
    assert "year" in response.json()


# --- Permissions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, permissions, allowed",
    [
        (Role.OWNER, None, True),
        (Role.MANAGER, None, True),
        (Role.STAFF, [Perm.VIEW_FINANCE, Perm.EXPORT_DATA], True),
        (Role.MANAGER, [Perm.VIEW_FINANCE, Perm.MANAGE_FINANCE, Perm.VIEW_ALL_EARNINGS], False),
        (Role.STAFF, [Perm.EXPORT_DATA], False),
        (Role.RECEPTION, None, False),
    ],
)
def test_exporting_needs_view_finance_and_export_data(
    role, permissions, allowed, api_client_for, tenant_a
):
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    responses = [
        client.get(reverse(EXPENSES)),
        client.get(reverse(REVENUE)),
        client.get(reverse(YEAR), {"year": 2026}),
    ]

    assert {response.status_code for response in responses} == ({200} if allowed else {403})


def test_exporting_needs_a_login(client):
    responses = [client.get(reverse(name)) for name in (EXPENSES, REVENUE, YEAR)]

    assert {response.status_code for response in responses} <= {401, 403}
