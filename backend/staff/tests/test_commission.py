import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from services.models import Service, ServiceCategory
from staff.commission import commission_rate
from staff.models import CommissionRate, StaffMember

pytestmark = pytest.mark.django_db

RATES = "commission-rate-list"
JAN_1 = dt.date(2027, 1, 1)
FEB_1 = dt.date(2027, 2, 1)
MAR_1 = dt.date(2027, 3, 1)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def ola(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ola")


@pytest.fixture
def nails(tenant_a):
    return ServiceCategory.objects.create(tenant=tenant_a, name="Paznokcie")


@pytest.fixture
def manicure(tenant_a, nails):
    return Service.objects.create(tenant=tenant_a, category=nails, name="Manicure")


@pytest.fixture
def pedicure(tenant_a, nails):
    return Service.objects.create(tenant=tenant_a, category=nails, name="Pedicure")


@pytest.fixture
def laser(tenant_a):
    category = ServiceCategory.objects.create(tenant=tenant_a, name="Depilacja")
    return Service.objects.create(tenant=tenant_a, category=category, name="Laser")


def rate(person, value, valid_from, category=None, service=None) -> CommissionRate:
    return CommissionRate.objects.create(
        tenant=person.tenant,
        staff_member=person,
        category=category,
        service=service,
        rate=None if value is None else Decimal(value),
        valid_from=valid_from,
    )


def post(client, person, value, valid_from=FEB_1, **extra):
    data = {"staff_member": person.pk, "rate": value, "valid_from": str(valid_from), **extra}
    return client.post(reverse(RATES), data, format="json")


def rates(person) -> list[tuple[int | None, int | None, str | None, dt.date]]:
    return [
        (
            row.category_id,
            row.service_id,
            None if row.rate is None else str(row.rate),
            row.valid_from,
        )
        for row in CommissionRate.objects.filter(staff_member=person).order_by("valid_from", "pk")
    ]


# --- commission_rate -----------------------------------------------------------------------------


def test_the_most_specific_rate_wins(ola, nails, manicure, pedicure, laser):
    rate(ola, "30", JAN_1)
    rate(ola, "38", JAN_1, category=nails)
    rate(ola, "40", JAN_1, service=pedicure)

    assert commission_rate(ola, manicure, FEB_1) == Decimal("38")
    assert commission_rate(ola, pedicure, FEB_1) == Decimal("40")
    assert commission_rate(ola, laser, FEB_1) == Decimal("30")


def test_the_rate_valid_on_the_date_wins(ola, nails, manicure):
    rate(ola, "30", JAN_1)
    rate(ola, "35", MAR_1)
    rate(ola, "38", FEB_1, category=nails)

    assert commission_rate(ola, manicure, dt.date(2026, 12, 31)) == Decimal(0)
    assert commission_rate(ola, manicure, JAN_1) == Decimal("30")
    assert commission_rate(ola, manicure, FEB_1) == Decimal("38")
    assert commission_rate(ola, manicure, MAR_1) == Decimal("38")


def test_an_empty_rate_sends_back_to_the_broader_one(ola, nails, manicure):
    rate(ola, "30", JAN_1)
    rate(ola, "38", JAN_1, category=nails)
    rate(ola, "45", JAN_1, service=manicure)
    rate(ola, None, FEB_1, service=manicure)
    rate(ola, None, MAR_1, category=nails)

    assert commission_rate(ola, manicure, JAN_1) == Decimal("45")
    assert commission_rate(ola, manicure, FEB_1) == Decimal("38")
    assert commission_rate(ola, manicure, MAR_1) == Decimal("30")


def test_without_a_rate_commission_is_zero(ola, ewa_of_b, manicure):
    rate(ewa_of_b, "50", JAN_1)

    assert commission_rate(ola, manicure, FEB_1) == Decimal(0)


@pytest.fixture
def ewa_of_b(tenant_b):
    return StaffMember.objects.create(tenant=tenant_b, first_name="Ewa")


# --- API -----------------------------------------------------------------------------------------


def test_the_owner_sets_rates_and_the_past_keeps_its_rate(owner, ola, nails, manicure):
    first = post(owner, ola, "30.00", JAN_1)
    category = post(owner, ola, "38.50", FEB_1, category=nails.pk)
    later = post(owner, ola, "32", MAR_1)

    assert first.status_code == category.status_code == later.status_code == 201
    assert category.json() == {
        "id": category.json()["id"],
        "staff_member": ola.pk,
        "category": nails.pk,
        "service": None,
        "rate": "38.50",
        "valid_from": "2027-02-01",
    }
    assert commission_rate(ola, manicure, JAN_1) == Decimal(30)
    assert rates(ola) == [
        (None, None, "30.00", JAN_1),
        (nails.pk, None, "38.50", FEB_1),
        (None, None, "32.00", MAR_1),
    ]


def test_a_rate_of_the_same_day_is_changed(owner, ola):
    post(owner, ola, "30", FEB_1)

    response = post(owner, ola, "31", FEB_1)

    assert response.status_code == 200
    assert rates(ola) == [(None, None, "31.00", FEB_1)]


def test_a_category_rate_ends_the_rates_of_its_services(
    owner, ola, nails, manicure, pedicure, laser
):
    rate(ola, "45", JAN_1, service=manicure)
    rate(ola, "20", JAN_1, service=laser)

    response = post(owner, ola, "38", FEB_1, category=nails.pk, whole_category=True)

    assert response.status_code == 201
    assert commission_rate(ola, manicure, JAN_1) == Decimal(45)
    assert commission_rate(ola, manicure, FEB_1) == Decimal(38)
    assert commission_rate(ola, pedicure, FEB_1) == Decimal(38)
    assert commission_rate(ola, laser, FEB_1) == Decimal(20)
    assert (None, manicure.pk, None, FEB_1) in rates(ola)
    assert len(rates(ola)) == 4


@pytest.mark.parametrize(
    ("value", "extra", "field"),
    [
        ("100.01", {}, "rate"),
        ("-1", {}, "rate"),
        ("30.125", {}, "rate"),
        (None, {}, "rate"),
        ("30", {"whole_category": True}, "category"),
    ],
)
def test_a_rate_must_make_sense(owner, ola, value, extra, field):
    response = post(owner, ola, value, **extra)

    assert response.status_code == 400
    assert list(response.json()) == [field]


def test_a_rate_is_for_a_category_or_a_service_not_both(owner, ola, nails, manicure):
    response = post(owner, ola, "30", category=nails.pk, service=manicure.pk)

    assert response.json() == {"service": ["Wybierz kategorię albo usługę, nie obie."]}


def test_an_override_can_follow_the_broader_rate_again(owner, ola, nails):
    response = post(owner, ola, None, category=nails.pk)

    assert response.status_code == 201
    assert response.json()["rate"] is None


def test_records_of_another_business_are_not_found(owner, ewa_of_b, ola, tenant_b):
    category = ServiceCategory.objects.create(tenant=tenant_b, name="Obca")

    assert list(post(owner, ewa_of_b, "30").json()) == ["staff_member"]
    assert list(post(owner, ola, "30", category=category.pk).json()) == ["category"]


def test_the_list_filters_by_person(owner, ola, tenant_a):
    ewa = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa")
    mine = rate(ola, "30", JAN_1)
    rate(ewa, "20", JAN_1)

    rows = owner.get(reverse(RATES), {"staff_member": ola.pk}).json()

    assert [row["id"] for row in rows] == [mine.pk]
    assert owner.get(reverse(RATES), {"staff_member": "x"}).status_code == 400


@pytest.mark.parametrize(
    "permissions",
    [[Perm.MANAGE_STAFF], [Perm.VIEW_ALL_EARNINGS], [Perm.EDIT_OWN_SCHEDULE]],
)
def test_rates_need_manage_staff_and_view_all_earnings(api_client_for, tenant_a, ola, permissions):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=permissions)
    rate(ola, "30", JAN_1)

    assert client.get(reverse(RATES)).status_code == 403
    assert post(client, ola, "40").status_code == 403


def test_a_manager_sees_the_rates(api_client_for, tenant_a, ola):
    manager = api_client_for(tenant_a, role=Role.MANAGER)
    rate(ola, "30", JAN_1)

    assert len(manager.get(reverse(RATES)).json()) == 1


def test_the_people_list_shows_no_rates(owner, ola):
    rate(ola, "30", JAN_1)

    person = owner.get(reverse("staffmember-list")).json()[0]

    assert not any("commission" in key or "rate" in key for key in person)
