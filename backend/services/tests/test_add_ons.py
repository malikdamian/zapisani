from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from services.models import AddOn, Service, ServiceCategory

pytestmark = pytest.mark.django_db

ADD_ONS = "add-on-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def face(tenant_a) -> ServiceCategory:
    return ServiceCategory.objects.create(tenant=tenant_a, name="Zabiegi na twarz")


def make_service(category, name, **fields) -> Service:
    return Service.objects.create(
        tenant=category.tenant, category=category, name=name, price=Decimal(200), **fields
    )


@pytest.fixture
def rf(face) -> Service:
    return make_service(face, "RF twarz")


@pytest.fixture
def peeling(face) -> Service:
    return make_service(face, "Peeling")


def detail(add_on, action="detail") -> str:
    return reverse(f"add-on-{action}", kwargs={"pk": add_on.pk})


def add(client, *services, **fields):
    data = {"name": "Lampa LED", "price": "50.00", "extra_minutes": 10} | fields
    data["services"] = [service.pk for service in services]
    return client.post(reverse(ADD_ONS), data, format="json")


def make(client, *services, **fields) -> AddOn:
    response = add(client, *services, **fields)
    assert response.status_code == 201, response.json()
    return AddOn.objects.get(pk=response.json()["id"])


def change(client, add_on, **fields):
    return client.patch(detail(add_on), fields, format="json")


# --- Permissions and tenants ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, permissions, can_read, can_change",
    [
        (Role.MANAGER, None, True, True),
        (Role.STAFF, [Perm.MANAGE_SERVICES], True, True),
        (Role.RECEPTION, None, True, False),
        (Role.STAFF, [Perm.MANAGE_OWN_BOOKINGS], True, False),
        # Staff without flags see only their calendar.
        (Role.STAFF, [], False, False),
    ],
)
def test_permissions(role, permissions, can_read, can_change, owner, api_client_for, tenant_a, rf):
    lamp = make(owner, rf)
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    reads = [
        client.get(reverse(ADD_ONS)),
        client.get(detail(lamp)),
        client.get(detail(lamp, "history")),
    ]
    writes = [
        add(client, rf, name="Szyja"),
        change(client, lamp, price="60.00"),
        client.post(detail(lamp, "move"), {"direction": "up"}, format="json"),
    ]

    assert {response.status_code for response in reads} == {200 if can_read else 403}
    expected = [201, 200, 204] if can_change else [403] * 3
    assert [response.status_code for response in writes] == expected


def test_another_salon_keeps_its_own_list(owner, api_client_for, tenant_b, rf):
    lamp = make(owner, rf)
    other = api_client_for(tenant_b, role=Role.OWNER)

    assert other.get(reverse(ADD_ONS)).json() == []
    assert other.get(detail(lamp)).status_code == 404
    assert change(other, lamp, price="1.00").status_code == 404
    # Neither can it use a service of the first salon.
    assert "services" in add(other, rf).json()

    category = ServiceCategory.objects.create(tenant=tenant_b, name="Twarz")
    make(other, make_service(category, "RF"))


# --- Fields --------------------------------------------------------------------------------------


def test_defaults(owner, rf):
    response = owner.post(
        reverse(ADD_ONS),
        {"name": "Żel chłodzący", "price": "30.00", "services": [rf.pk]},
        format="json",
    )

    assert response.status_code == 201
    assert response.json() | {"id": 0} == {
        "id": 0,
        "name": "Żel chłodzący",
        "price": "30.00",
        "extra_minutes": 0,
        "vat_rate": "23",
        "services": [rf.pk],
        "position": 0,
        "is_archived": False,
    }


@pytest.mark.parametrize(
    "fields, field",
    [
        ({"name": " "}, "name"),
        ({"price": "-1.00"}, "price"),
        ({"price": None}, "price"),
        ({"extra_minutes": -5}, "extra_minutes"),
        ({"extra_minutes": 7}, "extra_minutes"),
        ({"extra_minutes": 605}, "extra_minutes"),
        ({"vat_rate": "5"}, "vat_rate"),
    ],
)
def test_wrong_values(owner, rf, fields, field):
    response = add(owner, rf, **fields)

    assert response.status_code == 400
    assert list(response.json()) == [field]


def test_it_needs_a_service(owner, rf):
    lamp = make(owner, rf)

    assert "services" in add(owner, name="Szyja").json()
    assert "services" in change(owner, lamp, services=[]).json()


def test_an_archived_service_stays_only_where_it_is(owner, rf, peeling):
    lamp = make(owner, rf)
    for service in (rf, peeling):
        service.is_archived = True
        service.save()

    assert change(owner, lamp, services=[rf.pk], price="60.00").status_code == 200
    assert "services" in change(owner, lamp, services=[rf.pk, peeling.pk]).json()


def test_names_are_unique_among_active_add_ons(owner, rf):
    lamp = make(owner, rf)
    assert "name" in add(owner, rf, name="lampa led").json()

    assert change(owner, lamp, is_archived=True).status_code == 200
    make(owner, rf, name="lampa led")

    assert "name" in change(owner, lamp, is_archived=False).json()
    assert change(owner, lamp, is_archived=False, name="Lampa LED 2").status_code == 200


def test_order(owner, rf):
    lamp = make(owner, rf)
    neck = make(owner, rf, name="Szyja")

    owner.post(detail(neck, "move"), {"direction": "up"}, format="json")

    listed = [add_on["id"] for add_on in owner.get(reverse(ADD_ONS)).json()]
    assert listed == [neck.pk, lamp.pk]


# --- History -------------------------------------------------------------------------------------


def test_history_shows_the_price_and_the_services(owner, rf, peeling):
    lamp = make(owner, rf)
    change(owner, lamp, price="60.00")
    change(owner, lamp, services=[peeling.pk])

    entries = owner.get(detail(lamp, "history")).json()
    changes = [
        (change["field"], change["old"], change["new"])
        for entry in reversed(entries)
        if entry["action"] == "changed"
        for change in entry["changes"]
    ]

    assert changes == [
        ("services_added", None, "RF twarz"),
        ("price", "50,00", "60,00"),
        ("services_removed", None, "RF twarz"),
        ("services_added", None, "Peeling"),
    ]
