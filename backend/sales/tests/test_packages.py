"""Karnety (PKG-1): their values and statuses, the kinds, the lists and the rules for VAT."""

import datetime as dt
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingStatus
from core.models import Perm, Role
from finance.recurring import tenant_today
from sales.models import Package, PackageOffer, PackageUse, Sale, SaleItem, SalePayment
from sales.packages import fitting, package_state, treatments_value

from .conftest import at, visit

pytestmark = pytest.mark.django_db

OFFERS = reverse("package-offer-list")
PACKAGES = reverse("package-list")
SUMMARY = reverse("package-summary")
FITTING = reverse("package-fitting")


@pytest.fixture
def today(salon) -> dt.date:
    return tenant_today(salon.tenant)


def make_package(shop, *, client=None, services=None, days=100, **fields) -> Package:
    values = {
        "name": "Manicure, 6 zabiegów",
        "treatments": 6,
        "price": Decimal(600),
        "vat_rate": "8",
        "valid_until": tenant_today(shop.tenant) + dt.timedelta(days=days),
    }
    package = Package.objects.create(
        tenant=shop.tenant, client=client or shop.zofia, **(values | fields)
    )
    package.services.set(services or [shop.manicure])
    return package


def take(package, count=1, **fields) -> PackageUse:
    """Uses treatments at their value, like a checkout."""
    state = package_state(package, dt.date.min)
    value = treatments_value(package.price - state.used_value, state.left, count)
    values = {"kind": "treatment", "date": dt.date(2026, 11, 2)} | fields
    return PackageUse.objects.create(
        tenant=package.tenant, package=package, count=count, value=value, **values
    )


def pay(package, amount, *, day=dt.date(2026, 11, 2), method="card", **fields) -> Sale:
    amount = Decimal(amount)
    sale = Sale.objects.create(
        tenant=package.tenant,
        client=package.client,
        date=day,
        performed_on=day,
        total=amount,
        **fields,
    )
    SaleItem.objects.create(
        tenant=package.tenant,
        sale=sale,
        kind="package",
        package=package,
        name=package.name,
        list_price=amount,
        price=amount,
    )
    SalePayment.objects.create(tenant=package.tenant, sale=sale, method=method, amount=amount)
    return sale


def offer_data(shop, **fields):
    return {
        "name": "Manicure, 6 zabiegów",
        "services": [shop.manicure.pk],
        "treatments": 6,
        "price": "600.00",
    } | fields


def add_offer(client, shop, **fields) -> PackageOffer:
    response = client.post(OFFERS, offer_data(shop, **fields), format="json")
    assert response.status_code == 201, response.json()
    return PackageOffer.objects.get(pk=response.json()["id"])


def offer_url(offer) -> str:
    return reverse("package-offer-detail", kwargs={"pk": offer.pk})


def package_url(package) -> str:
    return reverse("package-detail", kwargs={"pk": package.pk})


def ids(response) -> list[int]:
    assert response.status_code == 200, response.json()
    return [row["id"] for row in response.json()]


# --- Values ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("price", "treatments", "values"),
    [
        ("1200", 6, ["200.00"] * 6),
        ("100", 3, ["33.33", "33.34", "33.33"]),
        ("1000", 7, ["142.86", "142.86", "142.86", "142.86", "142.85", "142.86", "142.85"]),
        ("0.02", 3, ["0.01", "0.01", "0.00"]),
        ("99.99", 1, ["99.99"]),
    ],
)
def test_the_values_of_all_treatments_add_up_to_the_price(salon, today, price, treatments, values):
    package = make_package(salon, price=Decimal(price), treatments=treatments)

    taken = [take(package).value for _ in range(treatments)]

    assert taken == [Decimal(value) for value in values]
    assert sum(taken) == Decimal(price)
    state = package_state(package, today)
    assert (state.left, state.next_value, state.status) == (0, None, "used")


def test_several_treatments_at_once_are_worth_their_share(salon, today):
    package = make_package(salon, price=Decimal(100), treatments=3)

    assert take(package, 2, kind="earlier").value == Decimal("66.67")
    assert package_state(package, today).next_value == Decimal("33.33")


def test_a_cancelled_use_gives_the_treatment_and_its_value_back(salon, today):
    package = make_package(salon, price=Decimal(100), treatments=3)
    take(package)
    use = take(package)

    use.is_cancelled = True
    use.save()

    state = package_state(package, today)
    assert (state.used, state.left, state.used_value) == (1, 2, Decimal("33.33"))


def test_a_correction_below_zero_gives_treatments_back(salon, today):
    package = make_package(salon)
    take(package, 2)
    PackageUse.objects.create(
        tenant=salon.tenant, package=package, kind="correction", count=-1, value=-100, date=today
    )

    state = package_state(package, today)
    assert (state.used, state.left, state.next_value) == (1, 5, Decimal(100))


def test_only_a_correction_can_be_below_zero(salon, today):
    package = make_package(salon)

    for kind, count in (("treatment", -1), ("correction", 0)):
        with pytest.raises(IntegrityError), transaction.atomic():
            PackageUse.objects.create(
                tenant=salon.tenant, package=package, kind=kind, count=count, value=0, date=today
            )


def test_one_visit_service_uses_one_karnet_at_a_time(salon):
    package = make_package(salon)
    item = visit(salon).items.get()
    first = take(package, booking_item=item)

    with pytest.raises(IntegrityError), transaction.atomic():
        take(package, booking_item=item)

    first.is_cancelled = True
    first.save()
    take(package, booking_item=item)


def test_only_active_sales_count_as_paid(salon, today):
    package = make_package(salon)
    pay(package, "200")
    pay(package, "100", is_voided=True)

    state = package_state(package, today)
    assert (state.paid, state.owed) == (Decimal(200), Decimal(400))


# --- Status ------------------------------------------------------------------------------------


def test_statuses(owner, salon):
    last_day = make_package(salon, days=0)
    expired = make_package(salon, days=-1)
    used = make_package(salon, treatments=1, days=-1)
    take(used)
    ended = make_package(salon, treatments=1, ended_at=timezone.now())
    take(ended)

    statuses = {row["id"]: row["status"] for row in owner.get(PACKAGES).json()}

    assert statuses == {
        last_day.pk: "active",
        expired.pk: "expired",
        used.pk: "used",
        ended.pk: "ended",
    }


def test_the_filters(owner, salon):
    running = make_package(salon, days=31)
    pay(running, "600")
    soon = make_package(salon, days=30)
    sooner = make_package(salon, days=2)
    pay(sooner, "100")
    expired = make_package(salon, days=-1)
    used = make_package(salon, treatments=1)
    take(used)
    pay(used, "600")
    ended = make_package(salon, ended_at=timezone.now())

    def found(status):
        return ids(owner.get(PACKAGES, {"status": status}))

    assert found("active") == [sooner.pk, soon.pk, running.pk]
    assert found("ending") == [sooner.pk, soon.pk]
    assert found("owed") == [expired.pk, sooner.pk, soon.pk]
    assert found("finished") == [ended.pk, used.pk, expired.pk]
    assert len(found("all")) == 6
    assert owner.get(PACKAGES, {"status": "lost"}).status_code == 400


def test_search_and_the_client_filter(owner, salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    hers = make_package(salon, name="Laser łydki, 6 zabiegów")
    other = make_package(salon, client=salon.iwona)

    assert ids(owner.get(PACKAGES, {"q": "lis"})) == [hers.pk]
    assert ids(owner.get(PACKAGES, {"q": "601234"})) == [hers.pk]
    assert ids(owner.get(PACKAGES, {"q": "zofia laser"})) == [hers.pk]
    assert ids(owner.get(PACKAGES, {"q": "wrona laser"})) == []
    assert ids(owner.get(PACKAGES, {"client": salon.iwona.pk})) == [other.pk]


def test_the_list_costs_no_query_per_karnet(owner, salon, django_assert_num_queries):
    take(make_package(salon))
    with CaptureQueriesContext(connection) as one:
        owner.get(PACKAGES)
    for _ in range(3):
        package = make_package(salon, client=salon.iwona)
        take(package)
        pay(package, "50")

    with django_assert_num_queries(len(one)):
        assert len(owner.get(PACKAGES).json()) == 4


# --- Details -----------------------------------------------------------------------------------


def test_the_details_show_uses_and_payments(owner, salon):
    package = make_package(salon, price=Decimal(100), treatments=3)
    pay(package, "40", day=dt.date(2026, 11, 2), received_by=salon.ola)
    pay(package, "60", day=dt.date(2026, 11, 9), method="cash")
    pay(package, "10", is_voided=True)
    item = visit(salon).items.get()
    take(package, date=dt.date(2026, 11, 2), booking_item=item, staff_member=salon.ania)
    take(package, date=dt.date(2026, 11, 3), is_cancelled=True)
    take(package, date=dt.date(2026, 11, 9), kind="no_show")

    body = owner.get(package_url(package)).json()

    assert (body["used"], body["left"], body["next_value"]) == (2, 1, "33.33")
    assert (body["paid"], body["owed"]) == ("100.00", "0.00")
    assert [
        (use["kind"], use["number"], use["value"], use["service_name"], use["staff_member_name"])
        for use in body["uses"]
    ] == [
        ("treatment", 1, "33.33", "Manicure hybrydowy", "Ania Kowal"),
        ("no_show", 2, "33.34", None, None),
    ]
    assert [
        (payment["date"], payment["amount"], payment["methods"], payment["received_by_name"])
        for payment in body["payments"]
    ] == [
        ("2026-11-02", "40.00", ["card"], "Ola Nowak"),
        ("2026-11-09", "60.00", ["cash"], None),
    ]


# --- Which karnet fits ---------------------------------------------------------------------------


def test_the_karnet_ending_first_fits_first(owner, salon, today):
    later = make_package(salon, days=60)
    first = make_package(salon, days=10, services=[salon.pedicure, salon.manicure])
    make_package(salon, client=salon.iwona)
    make_package(salon, services=[salon.pedicure])
    make_package(salon, ended_at=timezone.now())
    make_package(salon, days=-1)
    take(make_package(salon, treatments=1))
    query = {"client": salon.zofia.pk, "service": salon.manicure.pk}

    assert ids(owner.get(FITTING, query)) == [first.pk, later.pk]
    in_a_month = today + dt.timedelta(days=30)
    assert ids(owner.get(FITTING, query | {"date": in_a_month})) == [later.pk]
    assert list(fitting(salon.zofia, today, salon.consultation)) == []


def test_all_karnety_of_the_client_with_how_many_booked_visits_need_them(owner, salon):
    both = make_package(salon, days=10, services=[salon.pedicure, salon.manicure])
    pedicure = make_package(salon, days=20, services=[salon.pedicure])
    visit(salon)
    visit(salon, start=at(12), status=BookingStatus.SCHEDULED)
    visit(salon, start=at(14), service=salon.pedicure)
    visit(salon, start=at(16), status=BookingStatus.CANCELLED_CLIENT)
    visit(salon, start=at(18), client=salon.iwona)

    body = owner.get(FITTING, {"client": salon.zofia.pk}).json()

    assert [(row["id"], row["booked"]) for row in body] == [(both.pk, 3), (pedicure.pk, 1)]


def test_fitting_needs_a_client_and_service_of_the_business(owner, api_client_for, salon, tenant_b):
    query = {"client": salon.zofia.pk, "service": salon.manicure.pk}

    assert owner.get(FITTING).json().keys() == {"client"}
    assert api_client_for(tenant_b).get(FITTING, query).json().keys() == {"client", "service"}


# --- Sums ----------------------------------------------------------------------------------------


def test_the_sums(owner, salon):
    paid = make_package(salon)
    pay(paid, "600")
    take(paid)
    # More was used than paid: the salon owes nothing here, the client does.
    behind = make_package(salon)
    pay(behind, "100")
    take(behind, 3)
    expired = make_package(salon, days=-1)
    pay(expired, "200")
    make_package(salon, ended_at=timezone.now())

    assert owner.get(SUMMARY).json() == {
        "active_count": 2,
        "open_total": "500.00",
        "owed_total": "900.00",
    }


def test_the_sums_of_a_business_without_karnety(owner):
    assert owner.get(SUMMARY).json() == {
        "active_count": 0,
        "open_total": "0.00",
        "owed_total": "0.00",
    }


# --- Kinds ---------------------------------------------------------------------------------------


def test_a_kind_is_added_changed_and_archived(owner, salon):
    response = owner.post(OFFERS, offer_data(salon, price="1000", treatments=7), format="json")

    body = response.json()
    assert response.status_code == 201
    assert (body["validity_months"], body["vat_rate"]) == (18, salon.manicure.vat_rate)
    assert (body["treatment_price"], body["service_names"]) == ("142.86", ["Manicure hybrydowy"])

    offer = PackageOffer.objects.get()
    services = [salon.manicure.pk, salon.pedicure.pk]
    changed = owner.patch(offer_url(offer), {"services": services}, format="json")
    archived = owner.patch(offer_url(offer), {"is_archived": True}, format="json")

    assert sorted(changed.json()["services"]) == sorted(services)
    assert archived.json()["is_archived"] is True
    assert owner.delete(offer_url(offer)).status_code == 405
    # The name is free again.
    add_offer(owner, salon)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"services": []}, "services"),
        ({"treatments": 0}, "treatments"),
        ({"treatments": 101}, "treatments"),
        ({"price": "0"}, "price"),
        ({"validity_months": 0}, "validity_months"),
        ({"name": ""}, "name"),
        ({"name": "ZAJĘTA"}, "name"),
    ],
)
def test_a_kind_with_wrong_values_is_refused(owner, salon, change, field):
    add_offer(owner, salon, name="Zajęta")

    response = owner.post(OFFERS, offer_data(salon, name="Nowy") | change, format="json")

    assert response.status_code == 400
    assert response.json().keys() == {field}


def test_an_archived_service_cannot_be_added_but_may_stay(owner, salon):
    offer = add_offer(owner, salon)
    for service in (salon.manicure, salon.pedicure):
        service.is_archived = True
        service.save()
    both = [salon.manicure.pk, salon.pedicure.pk]

    refused = owner.patch(offer_url(offer), {"services": both}, format="json")
    kept = owner.patch(offer_url(offer), {"services": [both[0]], "price": "700"}, format="json")

    assert refused.status_code == 400
    assert "Pedicure" in refused.json()["services"][0]
    assert "Manicure" not in refused.json()["services"][0]
    assert kept.status_code == 200


def test_changing_a_kind_does_not_touch_karnety_already_sold(owner, salon):
    offer = add_offer(owner, salon)
    package = make_package(salon, offer=offer)

    owner.patch(offer_url(offer), {"price": "900.00", "name": "Inna"}, format="json")

    package.refresh_from_db()
    assert (package.price, package.name) == (Decimal(600), "Manicure, 6 zabiegów")


# --- One VAT rate --------------------------------------------------------------------------------


def set_vat(service, rate) -> None:
    service.vat_rate = rate
    service.save()


@pytest.fixture
def shared_offer(owner, salon) -> PackageOffer:
    for service in (salon.manicure, salon.pedicure):
        set_vat(service, "8")
    return add_offer(owner, salon, services=[salon.manicure.pk, salon.pedicure.pk])


def test_a_kind_cannot_mix_vat_rates(owner, salon):
    set_vat(salon.manicure, "8")
    set_vat(salon.pedicure, "23")
    mixed = offer_data(salon, services=[salon.manicure.pk, salon.pedicure.pk])

    response = owner.post(OFFERS, mixed, format="json")

    assert response.json() == {
        "services": ["Wszystkie usługi karnetu muszą mieć tę samą stawkę VAT."]
    }


def test_one_service_of_a_kind_cannot_change_its_vat_rate_alone(owner, salon, shared_offer):
    url = reverse("service-detail", kwargs={"pk": salon.manicure.pk})
    bulk = {"ids": [salon.manicure.pk], "vat_rate": "23"}

    alone = owner.patch(url, {"vat_rate": "23", "name": "Nowa nazwa"}, format="json")
    in_bulk = owner.post(reverse("service-bulk"), bulk, format="json")

    for response in (alone, in_bulk):
        assert response.status_code == 400
        assert shared_offer.name in response.json()["vat_rate"][0]
    salon.manicure.refresh_from_db()
    assert (salon.manicure.vat_rate, salon.manicure.name) == ("8", "Manicure hybrydowy")


def test_all_services_of_a_kind_change_their_vat_rate_together(owner, salon, shared_offer):
    bulk = {"ids": [salon.manicure.pk, salon.pedicure.pk], "vat_rate": "23"}

    assert owner.post(reverse("service-bulk"), bulk, format="json").status_code == 204
    assert owner.get(offer_url(shared_offer)).json()["vat_rate"] == "23"


def test_an_archived_kind_does_not_hold_the_vat_rate(owner, salon, shared_offer):
    url = reverse("service-detail", kwargs={"pk": salon.manicure.pk})
    owner.patch(offer_url(shared_offer), {"is_archived": True}, format="json")

    assert owner.patch(url, {"vat_rate": "23"}, format="json").status_code == 200
    restored = owner.patch(offer_url(shared_offer), {"is_archived": False}, format="json")
    assert restored.json().keys() == {"services"}


# --- Who may ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("permissions", "offers", "add", "packages", "sums"),
    [
        ([Perm.MANAGE_SERVICES], 200, 201, 403, 403),
        ([Perm.CLOSE_VISITS], 200, 403, 200, 403),
        ([Perm.VIEW_FINANCE], 403, 403, 200, 200),
        ([Perm.MANAGE_ALL_BOOKINGS, Perm.MANAGE_CLIENTS], 403, 403, 403, 403),
        ([], 403, 403, 403, 403),
    ],
)
def test_permissions(api_client_for, salon, permissions, offers, add, packages, sums):
    package = make_package(salon)
    client = api_client_for(salon.tenant, role=Role.STAFF, permissions=permissions)
    query = {"client": salon.zofia.pk, "service": salon.manicure.pk}

    assert client.get(OFFERS).status_code == offers
    assert client.post(OFFERS, offer_data(salon), format="json").status_code == add
    assert client.get(PACKAGES).status_code == packages
    assert client.get(package_url(package)).status_code == packages
    assert client.get(FITTING, query).status_code == packages
    assert client.get(SUMMARY).status_code == sums


def test_another_business_sees_and_uses_nothing(owner, api_client_for, salon, tenant_b):
    offer = add_offer(owner, salon)
    package = make_package(salon)
    stranger = api_client_for(tenant_b)

    assert stranger.get(OFFERS).json() == stranger.get(PACKAGES).json() == []
    assert stranger.get(SUMMARY).json()["active_count"] == 0
    assert stranger.get(package_url(package)).status_code == 404
    assert stranger.patch(offer_url(offer), {"price": "1"}, format="json").status_code == 404
    refused = stranger.post(OFFERS, offer_data(salon), format="json")
    assert refused.json().keys() == {"services"}
