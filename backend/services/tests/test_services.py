from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import Perm, Role
from services.models import ResourceType, Service, ServiceCategory

pytestmark = pytest.mark.django_db

CATEGORIES = "service-category-list"
SERVICES = "service-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def detail(name, item, action="detail") -> str:
    return reverse(f"{name}-{action}", kwargs={"pk": item.pk})


def add_category(client, name) -> ServiceCategory:
    response = client.post(reverse(CATEGORIES), {"name": name}, format="json")
    assert response.status_code == 201, response.json()
    return ServiceCategory.objects.get(pk=response.json()["id"])


def add_service(client, category, name, **fields):
    data = {"category": category.pk, "name": name, "price": "100.00"} | fields
    return client.post(reverse(SERVICES), data, format="json")


def make_service(client, category, name, **fields) -> Service:
    response = add_service(client, category, name, **fields)
    assert response.status_code == 201, response.json()
    return Service.objects.get(pk=response.json()["id"])


def names(category) -> list[str]:
    return list(
        category.services.filter(is_archived=False)
        .order_by("position", "pk")
        .values_list("name", flat=True)
    )


# --- Permissions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, permissions, can_change",
    [
        (Role.MANAGER, None, True),
        (Role.STAFF, [Perm.MANAGE_SERVICES], True),
        (Role.RECEPTION, None, False),
        (Role.STAFF, [Perm.MANAGE_OWN_BOOKINGS], False),
        (Role.STAFF, None, False),
    ],
)
def test_reading_needs_a_flag_and_changes_need_manage_services(
    role, permissions, can_change, owner, api_client_for, tenant_a
):
    nails = add_category(owner, "Paznokcie")
    empty = add_category(owner, "Pusta")
    service = make_service(owner, nails, "Manicure hybrydowy")
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    reads = [
        client.get(reverse(CATEGORIES)),
        client.get(detail("service-category", nails, "history")),
        client.get(reverse(SERVICES)),
        client.get(detail("service", service)),
        client.get(detail("service", service, "history")),
    ]
    changes = [
        client.post(reverse(CATEGORIES), {"name": "Brwi"}, format="json"),
        client.patch(detail("service-category", nails), {"name": "Dłonie"}, format="json"),
        client.post(
            detail("service-category", nails, "move"), {"direction": "down"}, format="json"
        ),
        client.post(
            reverse(SERVICES), {"category": nails.pk, "name": "X", "price": "1"}, format="json"
        ),
        client.patch(detail("service", service), {"price": "120"}, format="json"),
        client.post(detail("service", service, "move"), {"direction": "up"}, format="json"),
        client.post(
            detail("service-category", empty, "archive"), {"services": "archive"}, format="json"
        ),
    ]

    # Staff without any flag have only their calendar (UXR-8).
    bare = role == Role.STAFF and permissions is None
    assert {response.status_code for response in reads} == {403 if bare else 200}
    assert {response.status_code for response in changes} == (
        {201, 200, 204} if can_change else {403}
    )


# --- Categories --------------------------------------------------------------------------------


def test_a_new_category_goes_to_the_end_with_its_services(owner):
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "Manicure klasyczny")

    response = owner.post(reverse(CATEGORIES), {"name": "Brwi"}, format="json")

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "name": "Brwi",
        "position": 1,
        "is_archived": False,
        "services": [],
    }
    rows = owner.get(reverse(CATEGORIES)).json()
    assert [(row["name"], [s["name"] for s in row["services"]]) for row in rows] == [
        ("Paznokcie", ["Manicure klasyczny"]),
        ("Brwi", []),
    ]


def test_category_names_are_unique_ignoring_case(owner):
    add_category(owner, "Paznokcie")

    response = owner.post(reverse(CATEGORIES), {"name": "PAZNOKCIE"}, format="json")

    assert response.status_code == 400
    assert response.json() == {"name": ["Kategoria o tej nazwie już istnieje."]}


def test_categories_can_be_moved(owner):
    add_category(owner, "Paznokcie")
    brows = add_category(owner, "Brwi")

    owner.post(detail("service-category", brows, "move"), {"direction": "up"}, format="json")

    assert [row["name"] for row in owner.get(reverse(CATEGORIES)).json()] == ["Brwi", "Paznokcie"]


def test_a_category_with_active_services_is_not_archived_by_a_patch(owner):
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "Manicure")
    empty = add_category(owner, "Pusta")

    blocked = owner.patch(detail("service-category", nails), {"is_archived": True}, format="json")
    archived = owner.patch(detail("service-category", empty), {"is_archived": True}, format="json")

    assert (blocked.status_code, blocked.json()) == (
        400,
        {
            "is_archived": [
                "Ta kategoria ma aktywne usługi. Zarchiwizuj je razem z kategorią albo "
                "przenieś do innej kategorii."
            ]
        },
    )
    assert archived.status_code == 200


def test_archiving_a_category_can_archive_its_services(owner):
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "Manicure")
    make_service(owner, nails, "Pedicure")

    response = owner.post(
        detail("service-category", nails, "archive"), {"services": "archive"}, format="json"
    )

    assert response.status_code == 200
    assert response.json()["is_archived"] is True
    assert [service["is_archived"] for service in response.json()["services"]] == [True, True]


def test_archiving_a_category_can_move_its_services_to_the_end_of_another(owner):
    old = add_category(owner, "Stara")
    make_service(owner, old, "Manicure")
    make_service(owner, old, "Pedicure")
    make_service(owner, old, "Stara usługa", is_archived=True)
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "Żel")

    response = owner.post(
        detail("service-category", old, "archive"),
        {"services": "move", "category": nails.pk},
        format="json",
    )

    assert response.status_code == 200
    assert names(nails) == ["Żel", "Manicure", "Pedicure"]
    assert list(old.services.values_list("name", "is_archived")) == [("Stara usługa", True)]
    old.refresh_from_db()
    assert old.is_archived


def test_moving_services_needs_another_active_category_without_the_same_names(owner):
    old = add_category(owner, "Stara")
    make_service(owner, old, "Manicure")
    make_service(owner, old, "Pedicure")
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "manicure")
    archived = add_category(owner, "Archiwum")
    owner.patch(detail("service-category", archived), {"is_archived": True}, format="json")
    url = detail("service-category", old, "archive")

    responses = [
        owner.post(url, {"services": "move"}, format="json"),
        owner.post(url, {"services": "move", "category": old.pk}, format="json"),
        owner.post(url, {"services": "move", "category": archived.pk}, format="json"),
        owner.post(url, {"services": "move", "category": nails.pk}, format="json"),
    ]

    assert [response.status_code for response in responses] == [400] * 4
    assert responses[0].json() == {"category": ["Wybierz inną aktywną kategorię dla usług."]}
    assert responses[3].json() == {"category": ["Ta kategoria ma już usługi o nazwach: manicure."]}
    old.refresh_from_db()
    assert not old.is_archived
    assert names(old) == ["Manicure", "Pedicure"]


def test_another_tenants_category_is_not_a_target(owner, tenant_b):
    old = add_category(owner, "Stara")
    make_service(owner, old, "Manicure")
    other = ServiceCategory.objects.create(tenant=tenant_b, name="Obca")

    response = owner.post(
        detail("service-category", old, "archive"),
        {"services": "move", "category": other.pk},
        format="json",
    )

    assert response.status_code == 400
    assert not other.services.exists()


# --- Services ----------------------------------------------------------------------------------


def test_a_new_service_goes_to_the_end_of_its_category(owner, tenant_a):
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "Manicure klasyczny")
    manicure = ResourceType.objects.create(tenant=tenant_a, name="Manicure")

    response = add_service(
        owner,
        nails,
        "Manicure hybrydowy",
        duration_minutes=90,
        price="150.00",
        price_max="250.00",
        vat_rate="8",
        resource_type=manicure.pk,
        description="Z zdjęciem hybrydy.",
        is_online_bookable=True,
        requires_consent=True,
    )

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "category": nails.pk,
        "name": "Manicure hybrydowy",
        "duration_minutes": 90,
        "price": "150.00",
        "price_max": "250.00",
        "vat_rate": "8",
        "resource_type": manicure.pk,
        "return_weeks": None,
        "description": "Z zdjęciem hybrydy.",
        "is_online_bookable": True,
        "requires_consent": True,
        "external_id": "",
        "position": 1,
        "is_archived": False,
    }
    assert Service.objects.get(pk=response.json()["id"]).tenant == tenant_a


def test_a_service_needs_a_price_and_has_defaults(owner):
    nails = add_category(owner, "Paznokcie")

    missing = owner.post(reverse(SERVICES), {"category": nails.pk, "name": "X"}, format="json")
    added = add_service(owner, nails, "Manicure", price="0")

    assert missing.status_code == 400
    assert "price" in missing.json()
    body = added.json()
    assert (body["duration_minutes"], body["price_max"], body["vat_rate"]) == (None, None, "23")
    assert (body["is_online_bookable"], body["requires_consent"]) == (False, False)


@pytest.mark.parametrize("price_max", ["100.00", "99.99"])
def test_the_highest_price_is_above_the_price(owner, price_max):
    nails = add_category(owner, "Paznokcie")
    service = make_service(owner, nails, "Manicure", price="150", price_max="200")

    added = add_service(owner, nails, "Pedicure", price="100", price_max=price_max)
    changed = owner.patch(detail("service", service), {"price": "200"}, format="json")
    cleared = owner.patch(detail("service", service), {"price_max": None}, format="json")

    error = {"price_max": ["Cena maksymalna musi być wyższa niż cena."]}
    assert (added.status_code, added.json()) == (400, error)
    assert (changed.status_code, changed.json()) == (400, error)
    assert cleared.status_code == 200


@pytest.mark.parametrize(
    "duration, error",
    [
        (7, "Podaj czas w krokach co 5 minut."),
        (0, "Upewnij się, że ta wartość jest większa lub równa 5."),
        (605, "Upewnij się, że ta wartość jest mniejsza lub równa 600."),
    ],
)
def test_the_duration_is_in_steps_of_five_minutes(owner, duration, error):
    nails = add_category(owner, "Paznokcie")

    response = add_service(owner, nails, "Manicure", duration_minutes=duration)

    assert (response.status_code, response.json()) == (400, {"duration_minutes": [error]})


def test_names_are_unique_among_active_services_of_a_category(owner):
    nails = add_category(owner, "Paznokcie")
    feet = add_category(owner, "Stopy")
    first = make_service(owner, nails, "Manicure")
    owner.patch(detail("service", first), {"is_archived": True}, format="json")
    second = make_service(owner, nails, "MANICURE")

    taken = add_service(owner, nails, "manicure")
    other_category = add_service(owner, feet, "Manicure")
    restored = owner.patch(detail("service", first), {"is_archived": False}, format="json")
    moved = owner.patch(
        detail("service", Service.objects.get(pk=other_category.json()["id"])),
        {"category": nails.pk},
        format="json",
    )

    error = {"name": ["Ta kategoria ma już usługę o tej nazwie."]}
    assert (taken.status_code, taken.json()) == (400, error)
    assert other_category.status_code == 201
    assert (restored.status_code, restored.json()) == (400, error)
    assert (moved.status_code, moved.json()) == (400, error)
    assert second.name == "MANICURE"


def test_a_service_moved_to_another_category_goes_to_its_end(owner):
    nails = add_category(owner, "Paznokcie")
    feet = add_category(owner, "Stopy")
    make_service(owner, feet, "Pedicure")
    service = make_service(owner, nails, "Peeling stóp")

    response = owner.patch(detail("service", service), {"category": feet.pk}, format="json")

    assert response.status_code == 200
    assert names(feet) == ["Pedicure", "Peeling stóp"]


def test_archived_categories_and_station_types_take_no_new_services(owner, tenant_a):
    nails = add_category(owner, "Paznokcie")
    archived = add_category(owner, "Archiwum")
    owner.patch(detail("service-category", archived), {"is_archived": True}, format="json")
    station_type = ResourceType.objects.create(tenant=tenant_a, name="Stary", is_archived=True)
    service = make_service(owner, nails, "Manicure")

    in_archived = add_service(owner, archived, "Manicure")
    moved = owner.patch(detail("service", service), {"category": archived.pk}, format="json")
    on_archived_station = add_service(owner, nails, "Pedicure", resource_type=station_type.pk)

    assert in_archived.json() == {"category": ["Ta kategoria jest zarchiwizowana."]}
    assert moved.json() == {"category": ["Ta kategoria jest zarchiwizowana."]}
    assert on_archived_station.json() == {
        "resource_type": ["Ten typ stanowiska jest zarchiwizowany."]
    }


def test_services_can_be_moved_within_their_category(owner):
    nails = add_category(owner, "Paznokcie")
    make_service(owner, nails, "Manicure")
    pedicure = make_service(owner, nails, "Pedicure")

    response = owner.post(detail("service", pedicure, "move"), {"direction": "up"}, format="json")

    assert response.status_code == 204
    assert names(nails) == ["Pedicure", "Manicure"]


def test_the_external_code_is_read_only(owner):
    nails = add_category(owner, "Paznokcie")
    service = make_service(owner, nails, "Manicure", external_id="BM-1")

    owner.patch(detail("service", service), {"external_id": "BM-2"}, format="json")

    service.refresh_from_db()
    assert service.external_id == ""


def test_the_history_of_a_service_shows_price_changes(owner):
    nails = add_category(owner, "Paznokcie")
    service = make_service(owner, nails, "Manicure")
    owner.patch(detail("service", service), {"price": "120.00"}, format="json")

    entries = owner.get(detail("service", service, "history")).json()

    assert [(c["label"], c["old"], c["new"]) for c in entries[0]["changes"]] == [
        ("Cena", "100,00", "120,00")
    ]


# --- Station types and services ----------------------------------------------------------------


def test_a_station_type_lists_its_active_services_and_keeps_them_from_losing_it(owner, tenant_a):
    nails = add_category(owner, "Paznokcie")
    manicure = ResourceType.objects.create(tenant=tenant_a, name="Manicure")
    service = make_service(owner, nails, "Manicure", resource_type=manicure.pk)
    make_service(owner, nails, "Stary", resource_type=manicure.pk, is_archived=True)
    url = reverse("station-type-detail", kwargs={"pk": manicure.pk})

    listed = owner.get(url).json()["services"]
    blocked = owner.patch(url, {"is_archived": True}, format="json")
    owner.patch(detail("service", service), {"resource_type": None}, format="json")
    archived = owner.patch(url, {"is_archived": True}, format="json")

    assert listed == [{"id": service.pk, "name": "Manicure"}]
    assert (blocked.status_code, blocked.json()) == (
        400,
        {
            "is_archived": [
                "Aktywne usługi potrzebują tego typu stanowiska. Najpierw zmień im stanowisko."
            ]
        },
    )
    assert archived.status_code == 200


def test_prices_are_stored_as_decimals(owner):
    nails = add_category(owner, "Paznokcie")

    service = make_service(owner, nails, "Manicure", price="99.9")

    assert service.price == Decimal("99.90")


# --- Many services at once (FIX-8) -------------------------------------------------------------


def bulk(client, services, **changes):
    data = {"ids": [service.pk for service in services]} | changes
    return client.post(reverse("service-bulk"), data, format="json")


def test_a_whole_category_gets_a_vat_rate_consent_and_station_type_at_once(owner, tenant_a):
    nails = add_category(owner, "Paznokcie")
    tables = ResourceType.objects.create(tenant=tenant_a, name="Manicure")
    first = make_service(owner, nails, "Manicure", vat_rate="8")
    second = make_service(owner, nails, "Pedicure", vat_rate="23")
    other = make_service(owner, add_category(owner, "Brwi"), "Henna", vat_rate="8")

    assert bulk(owner, [first, second], vat_rate="23").status_code == 204
    for service in (first, second, other):
        service.refresh_from_db()
    assert [first.vat_rate, second.vat_rate, other.vat_rate] == ["23", "23", "8"]
    # Only the changed service has a new history row.
    assert (first.history.count(), second.history.count()) == (2, 1)
    assert first.history.first().history_user is not None

    assert (
        bulk(owner, [first, second], requires_consent=True, resource_type=tables.pk).status_code
        == 204
    )
    first.refresh_from_db()
    assert (first.requires_consent, first.resource_type, first.vat_rate) == (True, tables, "23")
    assert bulk(owner, [first], resource_type=None).status_code == 204
    first.refresh_from_db()
    assert first.resource_type is None


def test_a_return_interval_is_set_changed_and_cleared_with_history(owner):
    service = make_service(owner, add_category(owner, "Paznokcie"), "Manicure")
    url = detail("service", service)
    assert service.return_weeks is None

    assert owner.patch(url, {"return_weeks": 3}, format="json").json()["return_weeks"] == 3
    assert owner.patch(url, {"return_weeks": None}, format="json").json()["return_weeks"] is None

    assert [entry.return_weeks for entry in service.history.all()] == [None, 3, None]
    entries = owner.get(detail("service", service, "history")).json()
    assert [(c["label"], c["old"], c["new"]) for c in entries[1]["changes"]] == [
        ("Kolejna wizyta po (tygodnie)", None, "3")
    ]


@pytest.mark.parametrize(("weeks", "expected"), [(0, 400), (1, 201), (52, 201), (53, 400)])
def test_a_return_interval_is_from_1_to_52_weeks(owner, weeks, expected):
    response = add_service(owner, add_category(owner, "Paznokcie"), "Manicure", return_weeks=weeks)

    assert response.status_code == expected


def test_a_whole_category_gets_a_return_interval_and_loses_it_again(owner):
    nails = add_category(owner, "Paznokcie")
    services = [make_service(owner, nails, "Manicure"), make_service(owner, nails, "Pedicure")]
    other = make_service(owner, add_category(owner, "Brwi"), "Henna", return_weeks=4)

    def weeks() -> list[int | None]:
        for service in (*services, other):
            service.refresh_from_db()
        return [service.return_weeks for service in (*services, other)]

    assert bulk(owner, services, return_weeks=3).status_code == 204
    assert weeks() == [3, 3, 4]
    assert bulk(owner, services, vat_rate="23").status_code == 204
    assert weeks() == [3, 3, 4]
    assert bulk(owner, services, return_weeks=53).status_code == 400
    assert bulk(owner, services, return_weeks=None).status_code == 204
    assert weeks() == [None, None, 4]


def test_a_whole_category_goes_online(owner):
    nails = add_category(owner, "Paznokcie")
    services = [make_service(owner, nails, "Manicure"), make_service(owner, nails, "Pedicure")]

    def online() -> list[bool]:
        for service in services:
            service.refresh_from_db()
        return [service.is_online_bookable for service in services]

    assert bulk(owner, services, is_online_bookable=True).status_code == 204
    assert online() == [True, True]
    assert bulk(owner, services, vat_rate="23").status_code == 204
    assert online() == [True, True]
    assert bulk(owner, services[:1], is_online_bookable=False).status_code == 204
    assert online() == [False, True]


def test_a_bulk_change_is_all_or_nothing(owner, api_client_for, tenant_a, tenant_b):
    nails = add_category(owner, "Paznokcie")
    service = make_service(owner, nails, "Manicure", vat_rate="8")
    stranger = api_client_for(tenant_b, role=Role.OWNER)
    foreign = make_service(stranger, add_category(stranger, "Brwi"), "Henna", vat_rate="8")
    foreign_type = ResourceType.objects.create(tenant=tenant_b, name="Obcy")
    archived = ResourceType.objects.create(tenant=tenant_a, name="Stary", is_archived=True)

    mixed = bulk(owner, [service, foreign], vat_rate="23")

    assert mixed.json() == {"ids": ["Niektóre z usług nie istnieją."]}
    assert bulk(owner, [service], resource_type=foreign_type.pk).status_code == 400
    assert bulk(owner, [service], resource_type=archived.pk).status_code == 400
    assert bulk(owner, [service]).json() == {"non_field_errors": ["Wybierz, co zmienić."]}
    assert bulk(owner, [], vat_rate="23").status_code == 400
    service.refresh_from_db()
    foreign.refresh_from_db()
    assert (service.vat_rate, foreign.vat_rate) == ("8", "8")


@pytest.mark.parametrize(("role", "expected"), [(Role.MANAGER, 204), (Role.RECEPTION, 403)])
def test_a_bulk_change_needs_manage_services(role, expected, owner, api_client_for, tenant_a):
    service = make_service(owner, add_category(owner, "Paznokcie"), "Manicure")

    response = bulk(api_client_for(tenant_a, role=role), [service], vat_rate="23")

    assert response.status_code == expected
