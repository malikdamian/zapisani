import pytest
from django.urls import reverse

from core.models import Perm, Role
from services.models import Resource, ResourceType

pytestmark = pytest.mark.django_db

TYPES = "station-type-list"
STATIONS = "station-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def detail(name, item, action="detail") -> str:
    return reverse(f"{name}-{action}", kwargs={"pk": item.pk})


def add_type(client, name, count=None):
    data = {"name": name} if count is None else {"name": name, "count": count}
    response = client.post(reverse(TYPES), data, format="json")
    assert response.status_code == 201, response.json()
    return ResourceType.objects.get(pk=response.json()["id"])


def set_count(client, station_type, count):
    return client.patch(detail("station-type", station_type), {"count": count}, format="json")


def active_names(station_type) -> list[str]:
    return list(
        station_type.units.filter(is_archived=False).order_by("pk").values_list("name", flat=True)
    )


# --- Permissions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, permissions, can_change",
    [
        (Role.MANAGER, None, True),
        (Role.STAFF, [Perm.EDIT_OWN_SCHEDULE, Perm.MANAGE_SERVICES], True),
        (Role.RECEPTION, None, False),
        (Role.STAFF, [Perm.MANAGE_OWN_BOOKINGS], False),
        (Role.STAFF, None, False),
    ],
)
def test_reading_needs_a_flag_and_changes_need_manage_services(
    role, permissions, can_change, owner, api_client_for, tenant_a
):
    manicure = add_type(owner, "Manicure", 2)
    station = manicure.units.first()
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    reads = [
        client.get(reverse(TYPES)),
        client.get(detail("station-type", manicure)),
        client.get(detail("station-type", manicure, "history")),
        client.get(reverse(STATIONS)),
        client.get(detail("station", station, "history")),
    ]
    changes = [
        client.post(reverse(TYPES), {"name": "Pedicure"}, format="json"),
        client.patch(detail("station-type", manicure), {"count": 3}, format="json"),
        client.post(detail("station-type", manicure, "move"), {"direction": "up"}, format="json"),
        client.patch(detail("station", station), {"name": "Okno"}, format="json"),
    ]

    # Staff without any flag have only their calendar (UXR-8).
    bare = role == Role.STAFF and permissions is None
    assert {response.status_code for response in reads} == {403 if bare else 200}
    assert {response.status_code for response in changes} == (
        {201, 200, 204} if can_change else {403}
    )


# --- Station types -----------------------------------------------------------------------------


def test_a_new_type_gets_its_stations_and_goes_to_the_end(owner, tenant_a):
    add_type(owner, "Pedicure")

    response = owner.post(reverse(TYPES), {"name": "Manicure", "count": 3}, format="json")

    assert response.status_code == 201
    body = response.json()
    assert body | {"id": None, "units": None} == {
        "id": None,
        "name": "Manicure",
        "position": 1,
        "is_archived": False,
        "count": 3,
        "units": None,
        "services": [],
    }
    assert [unit["name"] for unit in body["units"]] == ["Manicure 1", "Manicure 2", "Manicure 3"]
    assert {unit.tenant for unit in Resource.objects.all()} == {tenant_a}
    assert [row["name"] for row in owner.get(reverse(TYPES)).json()] == ["Pedicure", "Manicure"]


def test_a_type_without_a_count_gets_one_station(owner):
    pedicure = add_type(owner, "Pedicure")

    assert active_names(pedicure) == ["Pedicure 1"]


@pytest.mark.parametrize("count", [0, 51])
def test_the_count_is_between_1_and_50(owner, count):
    response = owner.post(reverse(TYPES), {"name": "Manicure", "count": count}, format="json")

    assert response.status_code == 400
    assert "count" in response.json()
    assert not ResourceType.objects.exists()


def test_type_names_are_unique_ignoring_case(owner, tenant_a):
    manicure = add_type(owner, "Manicure")
    pedicure = add_type(owner, "Pedicure")

    added = owner.post(reverse(TYPES), {"name": "MANICURE"}, format="json")
    renamed = owner.patch(detail("station-type", pedicure), {"name": "manicure"}, format="json")
    same = owner.patch(detail("station-type", manicure), {"name": "manicure"}, format="json")

    error = {"name": ["Typ stanowiska o tej nazwie już istnieje."]}
    assert (added.status_code, added.json()) == (400, error)
    assert (renamed.status_code, renamed.json()) == (400, error)
    assert same.status_code == 200


def test_a_lower_count_archives_the_last_stations(owner):
    manicure = add_type(owner, "Manicure", 3)

    response = set_count(owner, manicure, 1)

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert [unit["name"] for unit in response.json()["units"]] == ["Manicure 1"]
    assert list(manicure.units.order_by("pk").values_list("name", "is_archived")) == [
        ("Manicure 1", False),
        ("Manicure 2", True),
        ("Manicure 3", True),
    ]


def test_a_higher_count_brings_archived_stations_back_before_adding_new_ones(owner):
    manicure = add_type(owner, "Manicure", 3)
    set_count(owner, manicure, 1)
    second = manicure.units.get(name="Manicure 2")

    response = set_count(owner, manicure, 4)

    assert response.json()["count"] == 4
    assert active_names(manicure) == ["Manicure 1", "Manicure 2", "Manicure 3", "Manicure 4"]
    assert manicure.units.get(name="Manicure 2").pk == second.pk
    assert manicure.units.count() == 4


def test_a_station_brought_back_gets_a_free_name_when_its_own_is_taken(owner):
    manicure = add_type(owner, "Manicure", 2)
    set_count(owner, manicure, 1)
    owner.patch(
        detail("station", manicure.units.get(name="Manicure 1")),
        {"name": "Manicure 2"},
        format="json",
    )

    set_count(owner, manicure, 2)

    assert active_names(manicure) == ["Manicure 2", "Manicure 1"]


def test_renaming_a_type_renames_stations_with_default_names(owner):
    manicure = add_type(owner, "Manicure", 3)
    owner.patch(
        detail("station", manicure.units.get(name="Manicure 2")),
        {"name": "Przy oknie"},
        format="json",
    )

    response = owner.patch(
        detail("station-type", manicure), {"name": "Stół manicure"}, format="json"
    )

    assert [unit["name"] for unit in response.json()["units"]] == [
        "Stół manicure 1",
        "Przy oknie",
        "Stół manicure 3",
    ]


def test_archived_types_stay_in_the_list_and_keep_their_stations(owner):
    manicure = add_type(owner, "Manicure", 2)

    response = owner.patch(detail("station-type", manicure), {"is_archived": True}, format="json")

    assert response.status_code == 200
    assert owner.get(reverse(TYPES)).json()[0] | {"id": None, "units": None} == {
        "id": None,
        "name": "Manicure",
        "position": 0,
        "is_archived": True,
        "count": 2,
        "units": None,
        "services": [],
    }


def test_types_can_be_moved(owner):
    add_type(owner, "Manicure")
    pedicure = add_type(owner, "Pedicure")

    response = owner.post(
        detail("station-type", pedicure, "move"), {"direction": "up"}, format="json"
    )

    assert response.status_code == 204
    assert [row["name"] for row in owner.get(reverse(TYPES)).json()] == ["Pedicure", "Manicure"]


def test_the_history_of_a_type_shows_its_changes(owner):
    manicure = add_type(owner, "Manicure")
    owner.patch(detail("station-type", manicure), {"name": "Stół manicure"}, format="json")

    entries = owner.get(detail("station-type", manicure, "history")).json()

    assert [change["new"] for change in entries[0]["changes"]] == ["Stół manicure"]


# --- Stations ----------------------------------------------------------------------------------


def test_a_station_can_be_renamed(owner):
    manicure = add_type(owner, "Manicure", 2)
    station = manicure.units.get(name="Manicure 1")

    response = owner.patch(detail("station", station), {"name": "Przy oknie"}, format="json")

    assert response.status_code == 200
    assert response.json() == {
        "id": station.pk,
        "resource_type": manicure.pk,
        "name": "Przy oknie",
        "is_archived": False,
    }


def test_station_names_are_unique_among_active_stations_of_the_type(owner):
    manicure = add_type(owner, "Manicure", 3)
    set_count(owner, manicure, 2)
    pedicure = add_type(owner, "Pedicure")
    first = manicure.units.get(name="Manicure 1")

    taken = owner.patch(detail("station", first), {"name": "manicure 2"}, format="json")
    archived = owner.patch(detail("station", first), {"name": "Manicure 3"}, format="json")
    other_type = owner.patch(
        detail("station", pedicure.units.get()), {"name": "Manicure 2"}, format="json"
    )

    assert (taken.status_code, taken.json()) == (
        400,
        {"name": ["Ten typ stanowiska ma już stanowisko o tej nazwie."]},
    )
    assert archived.status_code == other_type.status_code == 200


def test_type_and_archived_state_of_a_station_are_read_only(owner):
    manicure = add_type(owner, "Manicure", 2)
    pedicure = add_type(owner, "Pedicure")
    station = manicure.units.first()

    owner.patch(
        detail("station", station),
        {"resource_type": pedicure.pk, "is_archived": True},
        format="json",
    )

    station.refresh_from_db()
    assert (station.resource_type, station.is_archived) == (manicure, False)


def test_the_station_list_shows_every_station(owner):
    manicure = add_type(owner, "Manicure", 2)
    add_type(owner, "Pedicure")
    set_count(owner, manicure, 1)

    rows = owner.get(reverse(STATIONS)).json()

    assert [(row["name"], row["is_archived"]) for row in rows] == [
        ("Manicure 1", False),
        ("Manicure 2", True),
        ("Pedicure 1", False),
    ]
