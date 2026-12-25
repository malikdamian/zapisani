"""Karnety at checkout (PKG-2): selling, instalments, using, voiding, bulk closing and reports."""

import datetime as dt
import threading
from decimal import Decimal
from typing import Any, cast

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from bookings.clients import last_services
from bookings.models import BookingStatus
from core.models import Membership, Perm, Role
from finance.models import Revenue, RevenueKey, RevenueSource
from finance.recurring import add_months, tenant_today
from sales.checkout import ItemInput, PaymentInput, SaleInput, create_sale
from sales.models import Package, PackageOffer, PackageUse, Sale, SaleItem, SalePayment, Voucher
from sales.packages import package_state
from staff.commission import set_rate

from .conftest import PAST_MONDAY, add_item, at, visit
from .test_packages import make_package, pay, take

pytestmark = pytest.mark.django_db

SALES = reverse("sale-list")
TO_CLOSE = reverse("sale-to-close")
NOVEMBER = {"period": "month", "date": "2026-11-01"}


@pytest.fixture
def offer(salon) -> PackageOffer:
    offer = PackageOffer.objects.create(
        tenant=salon.tenant, name="Manicure", treatments=6, price=Decimal(600)
    )
    offer.services.set([salon.manicure])
    return offer


def post(api, booking=None, *, items=None, payments=(), **extra):
    body: dict[str, Any] = {"items": items or [], "payments": list(payments)} | extra
    if booking is not None:
        booking.refresh_from_db()
        body |= {"booking": booking.pk, "version": booking.version}
        body["items"] = [service(item) for item in booking.items.all()] + (items or [])
    return api.post(SALES, body, format="json")


def service(item, **fields) -> dict[str, Any]:
    return {"kind": "service", "booking_item": item.pk} | fields


def by_karnet(package, item=0, **fields) -> dict[str, Any]:
    return {"method": "package", "item": item, "package": package.pk} | fields


def card(amount) -> dict[str, Any]:
    return {"method": "card", "amount": amount}


def void(client, sale_id):
    return client.post(reverse("sale-void", kwargs={"pk": sale_id}), {"reason": "Pomyłka"})


def revenue(sale_id) -> dict[tuple[str, str], Decimal]:
    rows = Revenue.objects.filter(sale_id=sale_id, is_archived=False).select_related("source")
    return {(row.source.system_key, row.payment_method): row.gross_amount for row in rows}


def state(package):
    package.refresh_from_db()
    return package_state(package, tenant_today(package.tenant))


# --- Selling -----------------------------------------------------------------------------------


def test_selling_a_karnet_at_the_front_desk(reception, salon, offer):
    sold = {"kind": "package", "package_offer": offer.pk}

    response = post(reception, items=[sold], payments=[card("600.00")], client=salon.zofia.pk)

    assert response.status_code == 201, response.json()
    package = Package.objects.get()
    today = tenant_today(salon.tenant)
    assert (package.client, package.offer, package.name) == (salon.zofia, offer, "Manicure")
    assert (package.treatments, package.price, package.vat_rate) == (
        6,
        Decimal(600),
        salon.manicure.vat_rate,
    )
    assert list(package.services.all()) == [salon.manicure]
    assert package.valid_until == add_months(today, 18)
    assert (state(package).paid, state(package).owed) == (Decimal(600), Decimal(0))
    body = response.json()
    assert (body["items"][0]["name"], body["items"][0]["package"]) == (
        "Karnet: Manicure",
        package.pk,
    )
    assert body["items"][0]["commission_amount"] in (None, "0.00")
    assert revenue(body["id"]) == {(RevenueKey.PACKAGES, "card"): Decimal(600)}


def test_the_terms_can_be_changed_at_the_sale(owner, salon, offer):
    sold = {
        "kind": "package",
        "package_offer": offer.pk,
        "treatments": 4,
        "package_price": "500.00",
        "list_price": "200.00",
        "valid_until": "2099-01-31",
    }

    response = post(owner, items=[sold], payments=[card("200.00")], client=salon.zofia.pk)

    package = Package.objects.get()
    assert (package.treatments, package.price) == (4, Decimal(500))
    assert package.valid_until == dt.date(2099, 1, 31)
    assert (state(package).paid, state(package).owed) == (Decimal(200), Decimal(300))
    assert response.json()["items"][0]["name"] == "Karnet: Manicure, rata"


@pytest.mark.parametrize(
    ("change", "with_client"),
    [
        ({}, False),
        ({"package_offer": None}, True),
        ({"discount": "10.00"}, True),
        ({"is_free": True}, True),
        ({"list_price": "0.00"}, True),
        ({"list_price": "600.01"}, True),
        ({"package_price": "0.05"}, True),
        ({"valid_until": "2020-01-01"}, True),
    ],
)
def test_a_wrong_sale_of_a_karnet_is_refused(owner, salon, offer, change, with_client):
    sold = {"kind": "package", "package_offer": offer.pk} | change
    client = salon.zofia.pk if with_client else None

    response = post(owner, items=[sold], payments=[card("600.00")], client=client)

    assert response.status_code == 400
    assert response.json().keys() == {"items"}
    assert not Package.objects.exists()


def test_an_archived_kind_is_not_sold(owner, salon, offer):
    offer.is_archived = True
    offer.save()
    sold = {"kind": "package", "package_offer": offer.pk}

    response = post(owner, items=[sold], payments=[card("600.00")], client=salon.zofia.pk)

    assert response.json().keys() == {"items"}


def test_selling_without_a_visit_needs_the_cash_desk(staff_ania, salon, offer):
    sold = {"kind": "package", "package_offer": offer.pk}

    response = post(staff_ania, items=[sold], payments=[card("600.00")], client=salon.zofia.pk)

    assert response.status_code == 403


def test_another_business_cannot_sell_or_use_it(api_client_for, tenant_b, salon, offer):
    package = make_package(salon)
    stranger = api_client_for(tenant_b)

    sold = post(stranger, items=[{"kind": "package", "package_offer": offer.pk}])
    paid = post(stranger, items=[{"kind": "package", "package": package.pk}])
    used = post(
        stranger, items=[{"kind": "product", "name": "Krem"}], payments=[by_karnet(package)]
    )

    assert "package_offer" in sold.json()["items"]["0"]
    assert "package" in paid.json()["items"]["0"]
    assert "package" in used.json()["payments"]["0"]


# --- Instalments -------------------------------------------------------------------------------


def test_an_instalment_with_a_visit_and_without_one(owner, salon):
    package = make_package(salon)
    pay(package, "200")
    first = {"kind": "package", "package": package.pk, "list_price": "150.00"}

    with_visit = post(owner, visit(salon), items=[first], payments=[card("270.00")])
    rest = {"kind": "package", "package": package.pk}
    alone = post(owner, items=[rest], payments=[card("250.00")], client=salon.zofia.pk)

    assert revenue(with_visit.json()["id"]) == {
        (RevenueKey.TREATMENTS, "card"): Decimal(120),
        (RevenueKey.PACKAGES, "card"): Decimal(150),
    }
    assert revenue(alone.json()["id"]) == {(RevenueKey.PACKAGES, "card"): Decimal(250)}
    assert state(package).owed == 0
    package.sale = package.sale_items.earliest("pk").sale
    package.save()
    body = owner.get(reverse("package-detail", kwargs={"pk": package.pk})).json()
    assert [payment["is_sale"] for payment in body["payments"]] == [True, False, False]
    again = post(owner, items=[rest], payments=[card("1.00")], client=salon.zofia.pk)
    assert again.json().keys() == {"items"}


def test_more_than_owed_or_for_another_client_is_refused(owner, salon):
    package = make_package(salon)
    pay(package, "500")
    item = {"kind": "package", "package": package.pk, "list_price": "100.01"}

    too_much = post(owner, items=[item], payments=[card("100.01")], client=salon.zofia.pk)
    item["list_price"] = "100.00"
    other = post(owner, items=[item], payments=[card("100.00")], client=salon.iwona.pk)
    twice = post(owner, items=[item, item], payments=[card("200.00")], client=salon.zofia.pk)

    assert "100,00 zł" in too_much.json()["items"][0]
    for response in (other, twice):
        assert response.json().keys() == {"items"}
    assert state(package).owed == 100


# --- Using -------------------------------------------------------------------------------------


def test_a_visit_paid_only_with_a_karnet(reception, salon):
    package = make_package(salon, price=Decimal(1000), treatments=7)
    set_rate(salon.tenant, salon.ania, Decimal(40), dt.date(2026, 1, 1))
    booking = visit(salon, price="150", price_max="250")
    item = booking.items.get()

    response = post(reception, booking, payments=[by_karnet(package)])

    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["total"] == "142.86"
    assert (body["items"][0]["list_price"], body["items"][0]["price"]) == ("142.86", "142.86")
    payment = body["payments"][0]
    assert (payment["method"], payment["amount"], payment["package"], payment["sale_item"]) == (
        "package",
        "142.86",
        package.pk,
        body["items"][0]["id"],
    )
    assert SaleItem.objects.get().commission_amount == Decimal("57.14")
    use = PackageUse.objects.get()
    assert (use.kind, use.value, use.booking_item, use.staff_member, use.date) == (
        "treatment",
        Decimal("142.86"),
        item,
        salon.ania,
        at(10).date(),
    )
    assert revenue(body["id"]) == {}
    booking.refresh_from_db()
    assert booking.status == BookingStatus.COMPLETED


def test_the_visit_says_how_many_treatments_are_left(owner, api_client_for, salon):
    package = make_package(salon)
    booking = visit(salon)
    post(owner, booking, payments=[by_karnet(package)])
    url = reverse("booking-detail", kwargs={"pk": booking.pk})
    without = api_client_for(salon.tenant, Role.STAFF, [Perm.VIEW_ALL_BOOKINGS])

    (payment,) = owner.get(url).json()["sale"]["payments"]

    assert payment["package"] == {"name": package.name, "treatments": 6, "left": 5}
    assert without.get(url).json()["sale"]["payments"] == []


def test_a_karnet_and_other_payments_together(owner, salon):
    """Card and cash pay for the pedicure and the cream only."""
    package = make_package(salon)
    booking = visit(salon)
    add_item(salon, booking, salon.pedicure, salon.ola, at(11), "150")
    cream = {"kind": "product", "name": "Krem", "list_price": "50.00"}
    payments = [card("160.00"), by_karnet(package, amount="100.00")]

    response = post(
        owner, booking, items=[cream], payments=[*payments, {"method": "cash", "amount": "40.00"}]
    )

    body = response.json()
    assert response.status_code == 201, body
    assert body["total"] == "300.00"
    assert [payment["method"] for payment in body["payments"]] == ["package", "card", "cash"]
    assert revenue(body["id"]) == {
        (RevenueKey.TREATMENTS, "card"): Decimal(120),
        (RevenueKey.PRODUCTS, "card"): Decimal(40),
        (RevenueKey.TREATMENTS, "cash"): Decimal(30),
        (RevenueKey.PRODUCTS, "cash"): Decimal(10),
    }


def test_two_services_take_two_treatments(owner, salon):
    package = make_package(salon, price=Decimal(100), treatments=3)
    booking = visit(salon)
    add_item(salon, booking, salon.manicure, salon.ola, at(12), "120")

    response = post(owner, booking, payments=[by_karnet(package, 0), by_karnet(package, 1)])

    assert [item["price"] for item in response.json()["items"]] == ["33.33", "33.34"]
    assert state(package).left == 1


def test_a_karnet_sold_in_a_checkout_covers_a_service_in_it(owner, salon, offer):
    booking = visit(salon)
    sold = {"kind": "package", "package_offer": offer.pk, "list_price": "300.00"}
    use = {"method": "package", "item": 0, "package_item": 1}

    response = post(owner, booking, items=[sold], payments=[use, card("300.00")])

    assert response.status_code == 201, response.json()
    package = Package.objects.get()
    assert (package.client, state(package).left, state(package).owed) == (
        salon.zofia,
        5,
        Decimal(300),
    )
    assert response.json()["total"] == "400.00"
    assert revenue(response.json()["id"]) == {(RevenueKey.PACKAGES, "card"): Decimal(300)}


def test_the_karnet_must_be_valid_on_the_day_of_the_visit(owner, salon):
    """The visit was in time, although it is checked out later."""
    past = visit(salon, start=at(10, date=PAST_MONDAY))
    in_time = make_package(salon, valid_until=PAST_MONDAY)
    too_early = make_package(salon, valid_until=PAST_MONDAY - dt.timedelta(days=1))

    assert "01.11.2026" in post(owner, past, payments=[by_karnet(too_early)]).json()["payments"][0]
    assert post(owner, past, payments=[by_karnet(in_time)]).status_code == 201


def test_a_karnet_that_cannot_pay_is_refused(owner, salon):
    others = make_package(salon, client=salon.iwona)
    not_included = make_package(salon, services=[salon.pedicure])
    used_up = make_package(salon, treatments=1)
    take(used_up)
    ended = make_package(salon, ended_at=at(9))
    booking = visit(salon, start=at(10, date=PAST_MONDAY))

    for package in (others, not_included, used_up, ended):
        response = post(owner, booking, payments=[by_karnet(package)])
        assert response.status_code == 400, package
        assert response.json().keys() == {"payments"}
    assert not Sale.objects.exists()


def test_what_a_karnet_cannot_pay_for(owner, salon):
    package = make_package(salon)
    booking = visit(salon)
    booking.refresh_from_db()
    item = booking.items.get()
    base = {"booking": booking.pk, "version": booking.version}
    cream = {"kind": "product", "name": "Krem", "list_price": "50.00"}
    voucher = {"kind": "voucher", "list_price": "100.00", "recipient_name": "Ola Nowak"}
    instalment = {"kind": "package", "package": package.pk, "list_price": "100.00"}

    def refused(items, *payments):
        body = base | {"items": items, "payments": list(payments)}
        response = owner.post(SALES, body, format="json")
        return response.status_code == 400 and response.json().keys() == {"payments"}

    assert refused([service(item, is_free=True)], by_karnet(package))
    assert refused([service(item, discount="10.00")], by_karnet(package))
    for other in (cream, voucher, instalment):
        assert refused([service(item), other], by_karnet(package, 1), card("120.00"))
    assert refused([service(item)], by_karnet(package, 5))
    assert refused([service(item)], {"method": "package", "package": package.pk})
    assert refused([service(item)], {"method": "package", "item": 0})
    assert refused([service(item)], by_karnet(package), by_karnet(package))
    # Its value changed since the form was opened.
    assert refused([service(item)], by_karnet(package, amount="99.00"))
    # Nothing is left to pay.
    assert refused([service(item)], by_karnet(package), card("100.00"))
    assert not PackageUse.objects.exists()


def test_a_voucher_does_not_pay_for_a_covered_service(owner, salon):
    package = make_package(salon)
    booking = visit(salon)
    add_item(salon, booking, salon.pedicure, salon.ola, at(12), "150")
    Voucher.objects.create(
        tenant=salon.tenant, code="MANI1", kind="service", service=salon.manicure, value=150,
        balance=150, valid_until=dt.date(2099, 1, 1),
    )  # fmt: skip
    voucher = {"method": "voucher", "amount": "150.00", "voucher_code": "MANI1"}

    response = post(owner, booking, payments=[by_karnet(package), voucher])

    # The manicure is covered, so the voucher could only replace the pedicure: a warning.
    assert response.json().keys() == {"warnings"}


def test_the_last_price_of_a_service_is_not_the_value_of_a_treatment(owner, salon):
    old = visit(salon, start=at(10, date=PAST_MONDAY), price="130")
    post(owner, old, payments=[card("130.00")])
    recent = visit(salon, start=at(10, date=PAST_MONDAY + dt.timedelta(days=1)))
    post(owner, recent, payments=[by_karnet(make_package(salon))])

    assert [service.price for service in last_services(salon.zofia)] == [Decimal(130)]


@pytest.mark.django_db(transaction=True)
def test_two_checkouts_at_once_cannot_take_the_last_treatment(salon, make_member):
    membership = Membership.objects.get(user=make_member(salon.tenant))
    package = make_package(salon, treatments=1, price=Decimal(100))
    bookings = [visit(salon), visit(salon, person=salon.ola)]
    start = threading.Barrier(2)
    results: list[str] = []

    def close(booking):
        try:
            data = SaleInput(
                items=[ItemInput("service", booking_item=booking.items.get())],
                payments=[PaymentInput("package", item=0, package=package)],
                booking=booking,
                version=booking.version,
            )
            start.wait()
            create_sale(membership, data)
            results.append("saved")
        except ValidationError as error:
            results.append(next(iter(cast(dict[str, Any], error.detail))))
        except Exception as error:
            results.append(repr(error))
        finally:
            connection.close()

    threads = [threading.Thread(target=close, args=(booking,)) for booking in bookings]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["payments", "saved"]
    assert (Sale.objects.count(), PackageUse.objects.count()) == (1, 1)


# --- The checkout form -------------------------------------------------------------------------


def test_the_draft_has_the_karnety_of_the_client(owner, salon):
    last = make_package(salon, days=200, valid_until=dt.date(2099, 1, 1))
    first = make_package(salon, valid_until=at(10).date())
    owed = make_package(salon, valid_until=dt.date(2026, 1, 1))
    pay(owed, "100")
    paid_and_expired = make_package(salon, valid_until=dt.date(2026, 1, 1))
    pay(paid_and_expired, "600")
    make_package(salon, ended_at=at(9))
    make_package(salon, client=salon.iwona)

    draft = owner.get(reverse("sale-draft"), {"booking": visit(salon).pk}).json()

    assert [(row["id"], row["status"]) for row in draft["packages"]] == [
        (owed.pk, "expired"),
        (first.pk, "active"),
        (last.pk, "active"),
    ]
    assert (draft["packages"][1]["next_value"], draft["packages"][1]["value_left"]) == (
        "100.00",
        "600.00",
    )


# --- Do rozliczenia ----------------------------------------------------------------------------


def test_bulk_closing_uses_the_karnet_and_says_for_which_visits(reception, salon):
    """Two visits and one treatment left: the earlier visit gets it."""
    package = make_package(salon, treatments=1, price=Decimal(90))
    early = visit(salon, start=at(9, date=PAST_MONDAY), price="150", price_max="250")
    late = visit(salon, start=at(12, date=PAST_MONDAY))
    listed = {row["id"]: row["packages"] for row in reception.get(TO_CLOSE).json()}
    visits = []
    for booking in (early, late):
        booking.refresh_from_db()
        visits.append({"booking": booking.pk, "version": booking.version})

    response = reception.post(reverse("sale-bulk-close"), {"visits": visits}, format="json")

    assert listed == {
        early.pk: [
            {
                "booking_item": early.items.get().pk,
                "package": package.pk,
                "name": package.name,
                "treatments": 1,
                "number": 1,
                "left": 0,
                "value": "90.00",
            }
        ],
        late.pk: [],
    }
    assert response.json() == {"count": 2, "with_package": [early.pk]}
    assert list(Revenue.objects.values_list("gross_amount", flat=True)) == [Decimal(120)]
    assert PackageUse.objects.get().date == PAST_MONDAY


def test_bulk_closing_a_visit_covered_in_part(reception, salon):
    make_package(salon)
    booking = visit(salon, start=at(9, date=PAST_MONDAY))
    add_item(salon, booking, salon.pedicure, salon.ola, at(11, date=PAST_MONDAY), "150")
    booking.refresh_from_db()
    entry = {"booking": booking.pk, "version": booking.version, "method": "cash"}

    response = reception.post(reverse("sale-bulk-close"), {"visits": [entry]}, format="json")

    assert response.json() == {"count": 1, "with_package": [booking.pk]}
    assert revenue(Sale.objects.get().pk) == {(RevenueKey.TREATMENTS, "cash"): Decimal(150)}


def test_marking_no_shows_in_bulk_takes_nothing(reception, salon):
    package = make_package(salon)
    booking = visit(salon, start=at(9, date=PAST_MONDAY))
    booking.refresh_from_db()
    entry = {"booking": booking.pk, "version": booking.version}

    response = reception.post(reverse("sale-bulk-no-show"), {"visits": [entry]}, format="json")

    assert response.json() == {"count": 1, "with_package": []}
    assert state(package).left == 6


def test_the_list_costs_no_query_per_visit(reception, salon, django_assert_num_queries):
    make_package(salon)
    visit(salon, start=at(9, date=PAST_MONDAY))
    with CaptureQueriesContext(connection) as one:
        reception.get(TO_CLOSE)
    for hour in (11, 13):
        visit(salon, start=at(hour, date=PAST_MONDAY), client=salon.iwona)
    make_package(salon, client=salon.iwona)

    with django_assert_num_queries(len(one)):
        assert len(reception.get(TO_CLOSE).json()) == 3


# --- Voiding -----------------------------------------------------------------------------------


def test_voiding_gives_the_treatment_back(owner, salon):
    package = make_package(salon, price=Decimal(100), treatments=3)
    booking = visit(salon)
    sale = post(owner, booking, payments=[by_karnet(package)]).json()
    assert state(package).left == 2

    assert void(owner, sale["id"]).status_code == 200

    assert (state(package).left, state(package).next_value) == (3, Decimal("33.33"))
    assert owner.get(reverse("package-detail", kwargs={"pk": package.pk})).json()["uses"] == []
    # The visit can be checked out with the karnet again.
    assert post(owner, booking, payments=[by_karnet(package)]).status_code == 201


def test_voiding_an_instalment_makes_it_owed_again(owner, salon):
    package = make_package(salon)
    item = {"kind": "package", "package": package.pk, "list_price": "200.00"}
    sale = post(owner, items=[item], payments=[card("200.00")], client=salon.zofia.pk).json()

    void(owner, sale["id"])

    assert (state(package).owed, state(package).status) == (Decimal(600), "active")
    assert revenue(sale["id"]) == {}


def test_voiding_the_sale_of_a_karnet_ends_it(owner, salon, offer):
    sold = {"kind": "package", "package_offer": offer.pk}
    use = {"method": "package", "item": 0, "package_item": 1}
    sale = post(owner, visit(salon), items=[sold], payments=[use, card("600.00")]).json()

    assert void(owner, sale["id"]).status_code == 200

    package = Package.objects.get()
    assert (state(package).status, package.end_reason, package.ended_by) == (
        "ended",
        "Pomyłka",
        owner.user,
    )


@pytest.mark.parametrize("later", ["use", "instalment"])
def test_a_karnet_used_or_paid_for_later_keeps_its_sale(owner, salon, offer, later):
    sold = {"kind": "package", "package_offer": offer.pk, "list_price": "100.00"}
    sale = post(owner, items=[sold], payments=[card("100.00")], client=salon.zofia.pk).json()
    package = Package.objects.get()
    if later == "use":
        second = post(owner, visit(salon), payments=[by_karnet(package)])
    else:
        item = {"kind": "package", "package": package.pk}
        second = post(owner, items=[item], payments=[card("500.00")], client=salon.zofia.pk)

    refused = void(owner, sale["id"])
    assert refused.status_code == 400
    assert "Manicure" in refused.json()["sale"][0]
    assert not Sale.objects.get(pk=sale["id"]).is_voided

    void(owner, second.json()["id"])
    assert void(owner, sale["id"]).status_code == 200


def test_sales_of_an_ended_karnet_cannot_be_voided(owner, salon):
    package = make_package(salon)
    sale = post(owner, visit(salon), payments=[by_karnet(package)]).json()
    package.ended_at = at(9)
    package.save()

    assert void(owner, sale["id"]).status_code == 400
    assert state(package).left == 5


# --- Money counted once ------------------------------------------------------------------------


def test_reports_kasa_and_the_client_card_count_the_money_once(owner, salon):
    """A karnet for 600 zł sold and used once, next to a visit paid with 120 zł in cash."""
    set_rate(salon.tenant, salon.ania, Decimal(50), dt.date(2026, 1, 1))
    package = make_package(salon)
    pay(package, "600", day=PAST_MONDAY)
    covered = visit(salon, start=at(9, date=PAST_MONDAY))
    paid = visit(salon, start=at(12, date=PAST_MONDAY))
    sales = []
    for booking, payment in (
        (covered, by_karnet(package)),
        (paid, {"method": "cash", "amount": "120.00"}),
    ):
        sales.append(post(owner, booking, payments=[payment]).json()["id"])
    Sale.objects.filter(pk__in=sales).update(date=PAST_MONDAY)

    people = owner.get(reverse("report-people"), NOVEMBER).json()
    services = owner.get(reverse("report-services"), NOVEMBER).json()
    payments = owner.get(reverse("report-payments"), NOVEMBER).json()
    card_of_client = owner.get(reverse("booking-summary"), {"client": salon.zofia.pk}).json()

    assert (people["total"]["revenue"], people["total"]["commission"]) == ("220.00", "110.00")
    assert services["total"]["revenue"] == "220.00"
    assert {row["method"]: row["total"] for row in payments["methods"]} == {
        "card": "600.00",
        "cash": "120.00",
    }
    assert payments["revenue"]["total"] == "720.00"
    assert payments["packages_used"]["total"] == "100.00"
    assert payments["vouchers_used"]["total"] == "0.00"
    assert card_of_client["spent"] == "720.00"
    checkout_money = Revenue.objects.filter(sale__in=sales)
    assert [row.gross_amount for row in checkout_money] == [Decimal(120)]


def test_every_payment_method_but_karnety_needs_an_amount(owner, salon):
    response = post(owner, visit(salon), payments=[{"method": "card"}])

    assert response.json() == {"payments": {"0": {"amount": ["Podaj kwotę."]}}}
    assert not SalePayment.objects.exists()


def test_using_a_karnet_needs_close_visits(api_client_for, salon):
    booker = api_client_for(
        salon.tenant, role=Role.STAFF, permissions=[Perm.MANAGE_ALL_BOOKINGS, Perm.CASH_DESK]
    )

    response = post(booker, visit(salon), payments=[by_karnet(make_package(salon))])

    assert response.status_code == 403


def test_a_new_business_has_a_source_for_karnety(tenant_a):
    source = RevenueSource.objects.for_tenant(tenant_a).get(system_key=RevenueKey.PACKAGES)
    assert source.name == "Karnety"


def test_a_wrong_new_karnet_is_reported_before_its_use(owner, salon, offer):
    sold = {"kind": "package", "package_offer": offer.pk, "list_price": "900.00"}
    use = {"method": "package", "item": 0, "package_item": 1}

    response = post(owner, visit(salon), items=[sold], payments=[use, card("900.00")])

    assert "600,00 zł" in response.json()["items"][0]


# --- A visit changed after its sale was voided -------------------------------------------------


def test_a_reopened_visit_can_drop_a_service(owner, salon):
    booking = visit(salon)
    foot = add_item(salon, booking, salon.pedicure, salon.ania, at(11), "150")
    package = make_package(salon, services=[salon.pedicure])
    sale = post(owner, booking, payments=[by_karnet(package, 1), card("120.00")]).json()
    void(owner, sale["id"])
    booking.refresh_from_db()
    kept = booking.items.get(service=salon.manicure)

    response = owner.patch(
        reverse("booking-detail", args=[booking.pk]),
        {
            "version": booking.version,
            "items": [
                {
                    "service": kept.service_id,
                    "staff_member": kept.staff_member_id,
                    "starts_at": kept.starts_at.isoformat(),
                }
            ],
        },
        format="json",
    )

    assert response.status_code == 200, response.json()
    assert list(booking.items.all()) == [kept]
    sold = SaleItem.objects.get(sale_id=sale["id"], service=salon.pedicure)
    assert (sold.name, sold.booking_item) == (foot.service.name, None)
    use = PackageUse.objects.get()
    assert (use.is_cancelled, use.booking_item, state(package).left) == (True, None, 6)
