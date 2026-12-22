from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Role
from services.models import Resource, ResourceType, Service, ServiceCategory
from services.stations import set_unit_count
from staff.models import PALETTE, StaffMember, StaffService, StaffStation

pytestmark = pytest.mark.django_db

MEMBERS = "staffmember-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def ola(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ola")


@pytest.fixture
def nails(tenant_a):
    category = ServiceCategory.objects.create(tenant=tenant_a, name="Paznokcie")
    return [
        Service.objects.create(tenant=tenant_a, category=category, name=name, price=Decimal(100))
        for name in ("Manicure", "Pedicure", "Żel")
    ]


@pytest.fixture
def tables(tenant_a):
    manicure = ResourceType.objects.create(tenant=tenant_a, name="Manicure")
    set_unit_count(manicure, 3)
    return list(manicure.units.order_by("pk"))


def detail(member, action="detail") -> str:
    return reverse(f"staffmember-{action}", kwargs={"pk": member.pk})


def patch(client, member, data):
    return client.patch(detail(member), data, format="json")


# --- Colour, bookings, order ---------------------------------------------------------------------


def test_new_people_get_the_next_colour_and_go_to_the_end(owner):
    added = [
        owner.post(reverse(MEMBERS), {"first_name": name}, format="json").json()
        for name in ("Ola", "Ewa", "Ada")
    ]

    assert [(person["color"], person["position"]) for person in added] == [
        (PALETTE[0], 0),
        (PALETTE[1], 1),
        (PALETTE[2], 2),
    ]
    assert [person["first_name"] for person in owner.get(reverse(MEMBERS)).json()] == [
        "Ola",
        "Ewa",
        "Ada",
    ]


@pytest.mark.parametrize("color, saved", [("#a5d8ff", "#A5D8FF"), ("#123ABC", "#123ABC")])
def test_any_hex_colour_can_be_chosen(owner, ola, color, saved):
    response = patch(owner, ola, {"color": color, "takes_bookings": False})

    assert (response.json()["color"], response.json()["takes_bookings"]) == (saved, False)


@pytest.mark.parametrize("color", ["red", "#12345", "#GGGGGG", "A5D8FF"])
def test_a_colour_must_be_hex(owner, ola, color):
    response = patch(owner, ola, {"color": color})

    assert (response.status_code, response.json()) == (
        400,
        {"color": ["Podaj kolor w formacie #RRGGBB."]},
    )


def test_people_are_moved_in_the_calendar_order(owner, tenant_a):
    for name in ("Ola", "Ewa", "Ada"):
        owner.post(reverse(MEMBERS), {"first_name": name}, format="json")
    ada = StaffMember.objects.get(first_name="Ada")

    response = owner.post(detail(ada, "move"), {"direction": "up"}, format="json")

    assert response.status_code == 204
    assert [person["first_name"] for person in owner.get(reverse(MEMBERS)).json()] == [
        "Ola",
        "Ada",
        "Ewa",
    ]


# --- Services ------------------------------------------------------------------------------------


def test_a_persons_services_are_saved_as_a_full_list(owner, ola, nails):
    manicure, pedicure, gel = nails

    first = patch(owner, ola, {"services": [manicure.pk, pedicure.pk]})
    second = patch(owner, ola, {"services": [pedicure.pk, gel.pk]})

    assert first.json()["services"] == [manicure.pk, pedicure.pk]
    assert second.json()["services"] == [pedicure.pk, gel.pk]
    assert sorted(ola.service_links.values_list("service__name", flat=True)) == ["Pedicure", "Żel"]


def test_removed_services_leave_a_history(owner, ola, nails):
    patch(owner, ola, {"services": [nails[0].pk]})
    patch(owner, ola, {"services": []})

    assert list(StaffService.history.values_list("history_type", flat=True)) == ["-", "+"]


def test_links_to_archived_services_stay_and_none_are_added(owner, ola, nails):
    manicure, pedicure, gel = nails
    patch(owner, ola, {"services": [manicure.pk]})
    manicure.is_archived = True
    manicure.save()
    pedicure.is_archived = True
    pedicure.save()

    refused = patch(owner, ola, {"services": [pedicure.pk]})
    saved = patch(owner, ola, {"services": [gel.pk]})

    assert (refused.status_code, refused.json()) == (
        400,
        {"services": ["Zarchiwizowanych usług nie można przypisać."]},
    )
    assert saved.json()["services"] == [manicure.pk, gel.pk]


def test_services_can_be_set_when_a_person_is_added(owner, nails):
    response = owner.post(
        reverse(MEMBERS), {"first_name": "Ola", "services": [nails[2].pk]}, format="json"
    )

    assert response.json()["services"] == [nails[2].pk]


# --- Own stations --------------------------------------------------------------------------------


def test_a_person_may_have_several_own_stations_of_a_type(owner, ola, tables, tenant_a):
    pedicure = ResourceType.objects.create(tenant=tenant_a, name="Pedicure")
    set_unit_count(pedicure, 1)
    seat = pedicure.units.get()

    two_tables = patch(owner, ola, {"stations": [tables[0].pk, tables[1].pk]})
    kept = StaffStation.objects.get(resource=tables[1])
    saved = patch(owner, ola, {"stations": [tables[1].pk, tables[1].pk, seat.pk]})
    still = StaffStation.objects.get(resource=tables[1])
    changed = patch(owner, ola, {"stations": [tables[2].pk]})

    assert two_tables.json()["stations"] == [tables[0].pk, tables[1].pk]
    assert saved.json()["stations"] == [tables[1].pk, seat.pk]
    assert still.pk == kept.pk
    assert changed.json()["stations"] == [tables[2].pk]
    assert list(StaffStation.objects.values_list("resource_type", "resource")) == [
        (tables[2].resource_type_id, tables[2].pk)
    ]


def test_archived_stations_cannot_be_own_stations(owner, ola, tables):
    set_unit_count(tables[0].resource_type, 2)

    response = patch(owner, ola, {"stations": [tables[2].pk]})

    assert (response.status_code, response.json()) == (
        400,
        {"stations": ["Zarchiwizowanych stanowisk nie można przypisać."]},
    )


def test_two_people_may_share_a_station(owner, ola, tables, tenant_a):
    ewa = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa")

    patch(owner, ola, {"stations": [tables[0].pk]})
    response = patch(owner, ewa, {"stations": [tables[0].pk]})

    assert response.json()["stations"] == [tables[0].pk]


# --- Tenants -------------------------------------------------------------------------------------


def test_services_and_stations_of_another_tenant_cannot_be_assigned(owner, ola, tenant_b):
    category = ServiceCategory.objects.create(tenant=tenant_b, name="Obca")
    theirs = Service.objects.create(tenant=tenant_b, category=category, name="X", price=1)
    their_type = ResourceType.objects.create(tenant=tenant_b, name="Obcy")
    their_station = Resource.objects.create(
        tenant=tenant_b, resource_type=their_type, name="Obcy 1"
    )

    responses = [
        patch(owner, ola, {"services": [theirs.pk]}),
        patch(owner, ola, {"stations": [their_station.pk]}),
    ]

    assert [response.status_code for response in responses] == [400, 400]
    assert not StaffService.objects.exists()
    assert not StaffStation.objects.exists()


def test_colours_and_services_are_read_by_everyone(api_client_for, tenant_a, ola, nails):
    ola.color = "#A5D8FF"
    ola.save()
    StaffService.objects.create(tenant=tenant_a, staff_member=ola, service=nails[0])
    reception = api_client_for(tenant_a, role=Role.RECEPTION)

    response = reception.get(reverse(MEMBERS))

    assert [(p["color"], p["services"]) for p in response.json()] == [("#A5D8FF", [nails[0].pk])]
