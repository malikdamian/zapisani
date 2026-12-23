"""Extending, correcting and ending karnety, and those sold before the switch-over (PKG-6)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.models import CashDayClose, Expense, ExpenseCategory, Revenue
from finance.recurring import tenant_today
from sales.models import Package, PackageOffer, PackageUse, Sale

from .conftest import visit
from .test_package_sales import by_karnet, card, post, void
from .test_packages import make_package, pay, take

pytestmark = pytest.mark.django_db

PACKAGES = reverse("package-list")


@pytest.fixture
def today(salon) -> dt.date:
    return tenant_today(salon.tenant)


def url(package, name="detail") -> str:
    return reverse(f"package-{name}", kwargs={"pk": package.pk})


def extend(api, package, day):
    return api.patch(url(package), {"valid_until": day}, format="json")


def correct(api, package, left, note="Pomyłka"):
    return api.post(url(package, "correct"), {"left": left, "note": note}, format="json")


def end(api, package, refund, method="cash", reason="Rezygnacja"):
    body = {"refund": refund, "method": method, "reason": reason}
    return api.post(url(package, "end"), body, format="json")


def close_day(shop, day):
    CashDayClose.objects.create(
        tenant=shop.tenant,
        date=day,
        opening_cash=0,
        expected_cash=0,
        counted_cash=0,
        left_cash=0,
    )


# --- Extending -----------------------------------------------------------------------------------


def test_an_expired_karnet_works_again_after_extending(owner, salon, today):
    package = make_package(salon, days=-1)
    later = today + dt.timedelta(days=30)

    response = extend(owner, package, later)

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["valid_until"]) == (
        "active",
        later.isoformat(),
    )
    changes = owner.get(url(package, "history")).json()[0]["changes"]
    assert [change["field"] for change in changes] == ["valid_until"]


def test_the_new_end_date_is_not_in_the_past(owner, salon, today):
    package = make_package(salon)

    response = extend(owner, package, today - dt.timedelta(days=1))

    assert response.status_code == 400
    assert "valid_until" in response.json()


# --- Correcting ----------------------------------------------------------------------------------


def test_treatments_can_be_taken_off_and_given_back(owner, salon):
    package = make_package(salon, treatments=3, price=Decimal(100))
    take(package)

    taken = correct(owner, package, 0, "Dwa zabiegi bez wizyty").json()

    assert (taken["left"], taken["status"], taken["value_left"]) == (0, "used", "0.00")
    [_, use] = taken["uses"]
    assert (use["kind"], use["count"], use["value"]) == ("correction", 2, "66.67")
    assert (use["note"], use["created_by_name"]) == ("Dwa zabiegi bez wizyty", owner.user.email)

    back = correct(owner, package, 3).json()

    assert (back["left"], back["value_left"], back["next_value"]) == (3, "100.00", "33.33")
    assert back["uses"][-1]["count"] == -3


def test_part_of_the_treatments_given_back_keeps_the_sum(owner, salon):
    package = make_package(salon, treatments=3, price=Decimal(100))
    take(package, count=2)

    data = correct(owner, package, 2).json()

    assert (data["left"], data["value_left"]) == (2, "66.67")


@pytest.mark.parametrize("left", [-1, 7, 6])
def test_the_number_stays_between_zero_and_the_total(owner, salon, left):
    package = make_package(salon)

    response = correct(owner, package, left)

    assert response.status_code == 400
    assert "left" in response.json()
    assert not PackageUse.objects.exists()


def test_a_correction_needs_a_note(owner, salon):
    response = correct(owner, make_package(salon), 5, note=" ")

    assert response.status_code == 400
    assert "note" in response.json()


def test_the_same_treatment_is_not_given_back_twice(owner, salon):
    package = make_package(salon)
    booking = visit(salon)
    sale = post(owner, booking, payments=[by_karnet(package)]).json()
    correct(owner, package, 6)

    refused = void(owner, sale["id"])

    assert refused.status_code == 400
    assert not Sale.objects.get().is_voided
    correct(owner, package, 5)
    assert void(owner, sale["id"]).status_code == 200
    assert owner.get(url(package)).json()["left"] == 6


# --- Ending --------------------------------------------------------------------------------------


def test_a_cash_refund_leaves_the_cash_box_today(owner, salon, today):
    package = make_package(salon)
    pay(package, 600)
    take(package, count=2)
    assert owner.get(url(package)).json()["suggested_refund"] == "400.00"

    response = end(owner, package, "350.00")

    assert response.status_code == 200
    data = response.json()
    assert (data["status"], data["end_reason"]) == ("ended", "Rezygnacja")
    assert data["refund"] == {"date": today.isoformat(), "amount": "350.00", "method": "cash"}
    expense = Expense.objects.get()
    assert (expense.date, expense.gross_amount, expense.from_cash_box) == (
        today,
        Decimal(350),
        True,
    )
    assert expense.category == ExpenseCategory.objects.get(
        tenant=salon.tenant, system_key="refunds"
    )
    assert package.name in expense.description
    day = owner.get(reverse("cash-desk-day"), {"date": today.isoformat()}).json()
    assert Decimal(day["cash_change"]) == -350


def test_the_suggested_refund_counts_what_was_really_paid(owner, salon):
    package = make_package(salon)
    pay(package, 200)
    pay(package, 150)
    take(package, count=2)

    assert owner.get(url(package)).json()["suggested_refund"] == "150.00"

    take(package, count=2)
    assert owner.get(url(package)).json()["suggested_refund"] == "0.00"
    # More than the suggestion is allowed, more than was paid is not.
    assert "refund" in end(owner, package, "350.01").json()
    assert end(owner, package, "350.00", method="transfer").status_code == 200
    expense = Expense.objects.get()
    assert (expense.payment_method, expense.from_cash_box) == ("transfer", False)


def test_ending_without_a_refund_makes_no_expense(owner, salon, today):
    package = make_package(salon)
    close_day(salon, today)

    response = end(owner, package, "0")

    assert (response.status_code, response.json()["refund"]) == (200, None)
    assert not Expense.objects.exists()


@pytest.mark.parametrize("method", ["cash", "transfer"])
def test_a_refund_is_refused_when_today_is_closed(owner, salon, today, method):
    package = make_package(salon)
    pay(package, 600)
    close_day(salon, today)

    response = end(owner, package, "100", method=method)

    assert response.status_code == 400
    assert "date" in response.json()
    package.refresh_from_db()
    assert package.ended_at is None
    assert not Expense.objects.exists()


def test_ending_needs_a_reason_and_a_known_method(owner, salon):
    package = make_package(salon)
    pay(package, 600)

    assert "reason" in end(owner, package, "0", reason=" ").json()
    assert "method" in end(owner, package, "10", method="card").json()
    assert "refund" in end(owner, package, "-1").json()


def test_an_ended_karnet_cannot_be_changed(owner, salon, today):
    package = make_package(salon)
    end(owner, package, "0")

    for response in (
        extend(owner, package, today),
        correct(owner, package, 1),
        end(owner, package, "0"),
    ):
        assert response.status_code == 400
        assert "package" in response.json()


def test_a_refund_taken_back_in_finance_is_not_shown(owner, salon):
    package = make_package(salon)
    pay(package, 600)
    end(owner, package, "100")
    expense = Expense.objects.get()
    expense.is_archived = True
    expense.save()

    assert owner.get(url(package)).json()["refund"] is None


# --- Karnety sold before the switch-over ---------------------------------------------------------


@pytest.fixture
def earlier(salon, today) -> dict[str, object]:
    return {
        "client": salon.zofia.pk,
        "name": "Laser, seria",
        "services": [salon.manicure.pk],
        "treatments": 6,
        "price": "600.00",
        "used": 2,
        "owed": "150.00",
        "valid_until": (today + dt.timedelta(days=200)).isoformat(),
    }


def add(api, data, **changes):
    return api.post(PACKAGES, data | changes, format="json")


def test_an_earlier_karnet_makes_no_sale_and_no_revenue(owner, salon, earlier):
    response = add(owner, earlier)

    assert response.status_code == 201
    data = response.json()
    assert (data["left"], data["paid"], data["owed"]) == (4, "450.00", "150.00")
    assert (data["next_value"], data["suggested_refund"]) == ("100.00", "250.00")
    assert (data["vat_rate"], data["payments"]) == (salon.manicure.vat_rate, [])
    assert [(use["kind"], use["count"]) for use in data["uses"]] == [("earlier", 2)]
    assert not Sale.objects.exists()
    assert not Revenue.objects.exists()


def test_an_earlier_karnet_pays_at_checkout_and_takes_an_instalment(owner, salon, earlier):
    package = Package.objects.get(pk=add(owner, earlier).json()["id"])
    booking = visit(salon)
    instalment = {"kind": "package", "package": package.pk, "list_price": "150.00"}

    response = post(
        owner, booking, items=[instalment], payments=[by_karnet(package), card("150.00")]
    )

    assert response.status_code == 201
    data = owner.get(url(package)).json()
    assert (data["left"], data["paid"], data["owed"]) == (3, "600.00", "0.00")
    assert Revenue.objects.get().gross_amount == 150


def test_an_earlier_karnet_can_copy_a_kind(owner, salon, earlier):
    offer = PackageOffer.objects.create(
        tenant=salon.tenant, name="Manicure", treatments=4, price=Decimal(400)
    )
    offer.services.set([salon.manicure])

    data = add(owner, earlier, offer=offer.pk, name="", services=[]).json()

    assert (data["name"], data["services"], data["treatments"]) == (
        "Manicure",
        [salon.manicure.pk],
        6,
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""),
        ("services", []),
        ("used", 6),
        ("owed", "600.01"),
        ("price", "0.05"),
        ("valid_until", "2020-01-01"),
    ],
)
def test_an_earlier_karnet_is_checked(owner, earlier, field, value):
    changes = {field: value} | ({"owed": "0"} if field == "price" else {})

    response = add(owner, earlier, **changes)

    assert response.status_code == 400
    assert list(response.json()) == [field]
    assert not Package.objects.exists()


# --- Permissions ---------------------------------------------------------------------------------


def test_only_manage_finance_changes_karnety(api_client_for, tenant_a, salon, today, earlier):
    package = make_package(salon)
    seller = api_client_for(
        tenant_a,
        role=Role.RECEPTION,
        permissions=[Perm.CLOSE_VISITS, Perm.CASH_DESK, Perm.VIEW_FINANCE],
    )
    for response in (
        extend(seller, package, today),
        correct(seller, package, 1),
        end(seller, package, "0"),
        add(seller, earlier),
    ):
        assert response.status_code == 403

    manager = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_FINANCE])
    assert correct(manager, package, 1).status_code == 200


def test_another_business_is_out_of_reach(api_client_for, tenant_b, salon, today, earlier):
    package = make_package(salon)
    stranger = api_client_for(tenant_b)

    assert extend(stranger, package, today).status_code == 404
    assert correct(stranger, package, 1).status_code == 404
    assert end(stranger, package, "0").status_code == 404
    response = add(stranger, earlier)
    assert (response.status_code, sorted(response.json())) == (400, ["client", "services"])
