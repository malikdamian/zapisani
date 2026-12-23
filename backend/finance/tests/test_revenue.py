from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.urls import reverse

from core.models import Perm, Role
from finance.defaults import default_revenue_sources
from finance.models import Revenue, RevenueSource

from .helpers import make_revenue, revenue_source

pytestmark = pytest.mark.django_db

SOURCES = "revenuesource-list"
REVENUE = "revenue-list"
PRODUCTS = "Sprzedaż kosmetyków"
VOUCHERS = "Sprzedaż voucherów"
PACKAGES = "Karnety"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def detail(name, item, action=None) -> str:
    return reverse(f"{name}-{action or 'detail'}", kwargs={"pk": item.pk})


def create(client, tenant, **fields):
    data = {
        "date": "2026-11-10",
        "gross_amount": "100.00",
        "source": revenue_source(tenant).pk,
    } | fields
    return client.post(reverse(REVENUE), data, format="json")


def patch(client, revenue, **fields):
    return client.patch(detail("revenue", revenue), fields, format="json")


def source_names(client) -> list[str]:
    return [row["name"] for row in client.get(reverse(SOURCES)).json() if not row["is_archived"]]


# --- Sources -----------------------------------------------------------------------------------


def test_a_new_business_starts_with_the_default_sources(owner):
    rows = owner.get(reverse(SOURCES)).json()

    assert [row["name"] for row in rows] == [source["name"] for source in default_revenue_sources()]
    assert [row["name"] for row in rows] == [
        "Zabiegi",
        "Szkolenia",
        PRODUCTS,
        VOUCHERS,
        PACKAGES,
    ]
    assert [row["name"] for row in rows if row["is_system"]] == [
        "Zabiegi",
        PRODUCTS,
        VOUCHERS,
        PACKAGES,
    ]
    assert [row["name"] for row in rows if row["tracks_purchase_cost"]] == [PRODUCTS]


def test_a_new_source_goes_to_the_end(owner):
    response = owner.post(
        reverse(SOURCES), {"name": "Vouchery", "tracks_purchase_cost": False}, format="json"
    )

    assert response.status_code == 201
    assert source_names(owner) == ["Zabiegi", "Szkolenia", PRODUCTS, VOUCHERS, PACKAGES, "Vouchery"]


def test_source_names_are_unique_ignoring_case(owner, tenant_a, tenant_b):
    response = owner.post(reverse(SOURCES), {"name": "zabiegi"}, format="json")
    renamed = owner.patch(
        detail("revenuesource", revenue_source(tenant_a)), {"name": "ZABIEGI"}, format="json"
    )

    assert response.status_code == 400
    assert response.json() == {"name": ["Źródło o tej nazwie już istnieje."]}
    assert renamed.status_code == 200
    assert revenue_source(tenant_b).name == "Zabiegi"


def test_archived_sources_stay_in_the_list(owner, tenant_a):
    training = revenue_source(tenant_a, "Szkolenia")
    owner.patch(detail("revenuesource", training), {"is_archived": True}, format="json")

    assert source_names(owner) == ["Zabiegi", PRODUCTS, VOUCHERS, PACKAGES]
    assert len(owner.get(reverse(SOURCES)).json()) == 5


def test_checkout_sources_can_be_renamed_but_not_archived(owner, tenant_a):
    url = detail("revenuesource", revenue_source(tenant_a))

    archived = owner.patch(url, {"is_archived": True}, format="json")
    renamed = owner.patch(url, {"name": "Usługi"}, format="json")

    assert archived.status_code == 400
    assert archived.json() == {
        "is_archived": [
            "Rozliczenia wizyt zapisują przychód w tym źródle, więc nie można go zarchiwizować."
        ]
    }
    assert renamed.json()["name"] == "Usługi"


def test_moving_swaps_sources(owner, tenant_a):
    products = revenue_source(tenant_a, PRODUCTS)

    response = owner.post(detail("revenuesource", products, "move"), {"direction": "up"})

    assert response.status_code == 204
    assert source_names(owner) == ["Zabiegi", PRODUCTS, "Szkolenia", VOUCHERS, PACKAGES]


# --- Permissions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, permissions, can_read, can_change",
    [
        (Role.MANAGER, None, True, True),
        (Role.STAFF, [Perm.EDIT_OWN_SCHEDULE, Perm.VIEW_FINANCE], True, False),
        (Role.STAFF, None, False, False),
    ],
)
def test_reading_needs_view_finance_and_changes_manage_finance(
    role, permissions, can_read, can_change, api_client_for, tenant_a
):
    client = api_client_for(tenant_a, role=role, permissions=permissions)
    source = revenue_source(tenant_a)
    revenue = make_revenue(tenant_a)
    reads = [
        client.get(reverse(SOURCES)),
        client.get(detail("revenuesource", source, "history")),
        client.get(reverse(REVENUE)),
        client.get(reverse("revenue-summary")),
        client.get(detail("revenue", revenue, "history")),
    ]
    changes = [
        create(client, tenant_a),
        patch(client, revenue, note="X"),
        client.post(reverse(SOURCES), {"name": "Vouchery"}, format="json"),
        client.patch(detail("revenuesource", source), {"name": "Usługi"}, format="json"),
        client.post(detail("revenuesource", source, "move"), {"direction": "down"}),
    ]

    assert {response.status_code for response in reads} == ({200} if can_read else {403})
    assert [response.status_code for response in changes] == (
        [201, 200, 201, 200, 204] if can_change else [403] * 5
    )


def test_revenue_and_sources_cannot_be_deleted_or_replaced(owner, tenant_a):
    for url in (
        detail("revenue", make_revenue(tenant_a)),
        detail("revenuesource", revenue_source(tenant_a)),
    ):
        assert owner.delete(url).status_code == 405
        assert owner.put(url, {}, format="json").status_code == 405


# --- Revenue -----------------------------------------------------------------------------------


def test_revenue_needs_only_the_date_source_and_amount(owner, tenant_a):
    response = create(owner, tenant_a)

    assert response.status_code == 201
    body = response.json()
    assert body["is_whole_month"] is False
    assert body["payment_method"] == ""
    assert body["purchase_cost"] is None
    assert body["margin"] is None
    assert body["created_by"] is not None
    assert Revenue.objects.get(pk=body["id"]).created_by is not None


def test_a_whole_month_is_saved_on_its_first_day(owner, tenant_a):
    response = create(owner, tenant_a, date="2026-11-17", is_whole_month=True)

    assert response.status_code == 201
    assert response.json()["date"] == "2026-11-01"


def test_changing_a_whole_month_keeps_the_first_day(owner, tenant_a):
    day = make_revenue(tenant_a, date=date(2026, 12, 14))
    month = make_revenue(tenant_a, date=date(2026, 11, 1), is_whole_month=True)

    assert patch(owner, day, is_whole_month=True).json()["date"] == "2026-12-01"
    assert patch(owner, month, date="2026-10-20").json()["date"] == "2026-10-01"
    assert patch(owner, month, is_whole_month=False, date="2026-10-20").json()["date"] == (
        "2026-10-20"
    )


def test_the_database_keeps_whole_months_on_the_first_day(tenant_a):
    with pytest.raises(IntegrityError):
        make_revenue(tenant_a, date=date(2026, 11, 2), is_whole_month=True)


def test_product_sales_show_the_margin(owner, tenant_a):
    products = revenue_source(tenant_a, PRODUCTS)

    response = create(
        owner, tenant_a, source=products.pk, gross_amount="250.00", purchase_cost="140.50"
    )

    assert response.status_code == 201
    assert response.json()["margin"] == "109.50"


def test_only_sources_that_record_it_take_the_purchase_cost(owner, tenant_a):
    products = revenue_source(tenant_a, PRODUCTS)
    sale = make_revenue(tenant_a, source=products, purchase_cost=Decimal("40.00"))

    created = create(owner, tenant_a, purchase_cost="40.00")
    moved = patch(owner, sale, source=revenue_source(tenant_a).pk)

    error = {"purchase_cost": ["To źródło nie zapisuje kosztu zakupu."]}
    assert (created.status_code, created.json()) == (400, error)
    assert (moved.status_code, moved.json()) == (400, error)
    assert (
        patch(owner, sale, source=revenue_source(tenant_a).pk, purchase_cost=None).json()[
            "purchase_cost"
        ]
        is None
    )


def test_turning_the_cost_off_does_not_block_older_revenue(owner, tenant_a):
    products = revenue_source(tenant_a, PRODUCTS)
    sale = make_revenue(tenant_a, source=products, purchase_cost=Decimal("40.00"))
    products.tracks_purchase_cost = False
    products.save()

    response = patch(owner, sale, note="Krem do rąk")

    assert response.status_code == 200
    assert response.json()["purchase_cost"] == "40.00"


@pytest.mark.parametrize(
    "fields, error_field",
    [
        ({"gross_amount": "0.00"}, "gross_amount"),
        ({"gross_amount": "-5.00"}, "gross_amount"),
        ({"source": "PRODUCTS", "purchase_cost": "-1.00"}, "purchase_cost"),
        ({"payment_method": "voucher"}, "payment_method"),
    ],
)
def test_wrong_values_are_rejected(owner, tenant_a, fields, error_field):
    if fields.get("source") == "PRODUCTS":
        fields = fields | {"source": revenue_source(tenant_a, PRODUCTS).pk}

    response = create(owner, tenant_a, **fields)

    assert response.status_code == 400
    assert list(response.json()) == [error_field]


def test_archived_sources_cannot_be_chosen(owner, tenant_a):
    training = revenue_source(tenant_a, "Szkolenia")
    training.is_archived = True
    training.save()
    revenue = make_revenue(tenant_a, source=training)

    response = create(owner, tenant_a, source=training.pk)

    assert response.status_code == 400
    assert response.json() == {"source": ["To źródło jest zarchiwizowane."]}
    assert patch(owner, revenue, note="Kurs manicure").status_code == 200
    assert patch(owner, revenue, source=training.pk, gross_amount="300.00").status_code == 200


def test_a_source_of_another_business_cannot_be_chosen(owner, tenant_a, tenant_b):
    response = create(owner, tenant_a, source=revenue_source(tenant_b).pk)

    assert response.status_code == 400
    assert list(response.json()) == ["source"]


def test_the_history_shows_the_changes(owner, tenant_a):
    revenue_id = create(owner, tenant_a).json()["id"]
    patch(owner, Revenue.objects.get(pk=revenue_id), gross_amount="120.00", payment_method="cash")

    entries = owner.get(reverse("revenue-history", kwargs={"pk": revenue_id})).json()

    assert [entry["action"] for entry in entries] == ["changed", "created"]
    assert {change["label"] for change in entries[0]["changes"]} == {
        "Kwota brutto",
        "Forma płatności",
    }
    assert "Dodał(a)" not in {change["label"] for change in entries[1]["changes"]}


# --- List, filters and totals ------------------------------------------------------------------


@pytest.fixture
def november(tenant_a):
    products = revenue_source(tenant_a, PRODUCTS)
    make_revenue(
        tenant_a,
        note="Listopad",
        date=date(2026, 11, 1),
        is_whole_month=True,
        gross_amount=Decimal("18000.00"),
    )
    make_revenue(
        tenant_a,
        note="Kremy",
        date=date(2026, 11, 20),
        source=products,
        gross_amount=Decimal("300.00"),
        purchase_cost=Decimal("180.00"),
        payment_method="card",
    )
    make_revenue(
        tenant_a,
        note="Serum",
        date=date(2026, 11, 21),
        source=products,
        gross_amount=Decimal("90.00"),
        payment_method="cash",
    )
    make_revenue(
        tenant_a,
        note="Kurs",
        date=date(2026, 11, 30),
        source=revenue_source(tenant_a, "Szkolenia"),
        gross_amount=Decimal("1500.00"),
        payment_method="transfer",
    )
    make_revenue(tenant_a, note="Archiwum", date=date(2026, 11, 15), is_archived=True)
    make_revenue(tenant_a, note="Październik", date=date(2026, 10, 31))


def listed(client, **params) -> list[str]:
    response = client.get(reverse(REVENUE), {"is_archived": "false"} | params)
    assert response.status_code == 200
    return [row["note"] for row in response.json()]


def test_the_list_is_newest_first(owner, november):
    assert listed(owner) == ["Kurs", "Serum", "Kremy", "Listopad", "Październik"]


@pytest.mark.parametrize(
    "params, notes",
    [
        (
            {"date_after": "2026-11-01", "date_before": "2026-11-30"},
            ["Kurs", "Serum", "Kremy", "Listopad"],
        ),
        ({"payment_method": "cash"}, ["Serum"]),
        ({"is_archived": "true"}, ["Archiwum"]),
    ],
)
def test_revenue_can_be_filtered(owner, november, params, notes):
    assert listed(owner, **params) == notes


def test_revenue_can_be_filtered_by_source(owner, tenant_a, november):
    assert listed(owner, source=revenue_source(tenant_a, PRODUCTS).pk) == ["Serum", "Kremy"]


def test_the_summary_has_totals_for_each_source(owner, tenant_a, november):
    response = owner.get(
        reverse("revenue-summary"),
        {"is_archived": "false", "date_after": "2026-11-01", "date_before": "2026-11-30"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["count"], body["gross_total"]) == (4, "19890.00")
    assert (body["purchase_cost_total"], body["margin_total"]) == ("180.00", "120.00")
    assert [
        (row["source_id"], row["count"], row["gross_total"], row["margin_total"])
        for row in body["sources"]
    ] == [
        (revenue_source(tenant_a).pk, 1, "18000.00", "0.00"),
        (revenue_source(tenant_a, "Szkolenia").pk, 1, "1500.00", "0.00"),
        (revenue_source(tenant_a, PRODUCTS).pk, 2, "390.00", "120.00"),
    ]
    assert body["payment_methods"] == [
        {"payment_method": "cash", "count": 1, "gross_total": "90.00"},
        {"payment_method": "card", "count": 1, "gross_total": "300.00"},
        {"payment_method": "transfer", "count": 1, "gross_total": "1500.00"},
        {"payment_method": "", "count": 1, "gross_total": "18000.00"},
    ]


def test_the_summary_follows_the_order_of_the_sources(owner, tenant_a, november):
    products = revenue_source(tenant_a, PRODUCTS)
    owner.post(detail("revenuesource", products, "move"), {"direction": "up"})
    owner.post(detail("revenuesource", products, "move"), {"direction": "up"})

    rows = owner.get(reverse("revenue-summary"), {"is_archived": "false"}).json()["sources"]

    assert rows[0]["source_id"] == products.pk


def test_other_businesses_revenue_is_not_counted(owner, tenant_b, november):
    make_revenue(tenant_b, gross_amount=Decimal("999.00"))

    body = owner.get(reverse("revenue-summary"), {"is_archived": "false"}).json()

    assert (body["count"], body["gross_total"]) == (5, "19990.00")
    assert RevenueSource.objects.filter(tenant=tenant_b).count() == 5
