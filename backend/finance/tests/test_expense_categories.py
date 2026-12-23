import pytest
from django.urls import reverse

from core.models import Perm, Role
from finance.defaults import default_expense_groups
from finance.models import ExpenseCategory, ExpenseGroup

pytestmark = pytest.mark.django_db

GROUPS = "expensegroup-list"
CATEGORIES = "expensecategory-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def group(tenant, name) -> ExpenseGroup:
    return ExpenseGroup.objects.get(tenant=tenant, name=name)


def group_names(client) -> list[str]:
    return [row["name"] for row in client.get(reverse(GROUPS)).json() if not row["is_archived"]]


def detail(name, item, action=None) -> str:
    return reverse(f"{name}-{action or 'detail'}", kwargs={"pk": item.pk})


def move(client, name, item, direction):
    return client.post(detail(name, item, "move"), {"direction": direction}, format="json")


# --- Default set -------------------------------------------------------------------------------


def test_a_new_business_starts_with_the_default_set(owner):
    rows = owner.get(reverse(GROUPS)).json()

    assert [
        (row["name"], [category["name"] for category in row["categories"]]) for row in rows
    ] == [
        (
            default["name"],
            default.get("categories", []) + ([default["refunds"]] if "refunds" in default else []),
        )
        for default in default_expense_groups()
    ]
    assert rows[0]["categories"][0]["name"] == "Czynsz za wynajem"
    assert [row["name"] for row in rows if row["is_system"]] == ["Pracownicy"]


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
    marketing = group(tenant_a, "Marketing")

    assert client.get(reverse(GROUPS)).status_code == (200 if can_read else 403)
    assert client.get(detail("expensegroup", marketing, "history")).status_code == (
        200 if can_read else 403
    )
    changes = [
        client.post(reverse(GROUPS), {"name": "Szkolenia"}, format="json"),
        client.patch(detail("expensegroup", marketing), {"name": "Reklama"}, format="json"),
        move(client, "expensegroup", marketing, "up"),
    ]
    assert {response.status_code for response in changes} == (
        {201, 200, 204} if can_change else {403}
    )


# --- Groups ------------------------------------------------------------------------------------


def test_a_new_group_goes_to_the_end(owner):
    response = owner.post(reverse(GROUPS), {"name": "Szkolenia"}, format="json")

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "name": "Szkolenia",
        "position": 5,
        "is_archived": False,
        "is_system": False,
        "categories": [],
    }
    assert group_names(owner)[-1] == "Szkolenia"


def test_group_names_are_unique_ignoring_case(owner, tenant_a):
    response = owner.post(reverse(GROUPS), {"name": " marketing "}, format="json")

    assert response.status_code == 400
    assert response.json() == {"name": ["Grupa o tej nazwie już istnieje."]}
    rename = owner.patch(
        detail("expensegroup", group(tenant_a, "Marketing")), {"name": "MARKETING"}, format="json"
    )
    assert rename.status_code == 200


def test_archived_groups_stay_in_the_list(owner, tenant_a):
    marketing = group(tenant_a, "Marketing")

    response = owner.patch(detail("expensegroup", marketing), {"is_archived": True}, format="json")

    assert response.status_code == 200
    assert "Marketing" not in group_names(owner)
    assert any(row["name"] == "Marketing" for row in owner.get(reverse(GROUPS)).json())


def test_the_system_group_cannot_be_archived_or_get_categories(owner, tenant_a):
    staff = group(tenant_a, "Pracownicy")

    archive = owner.patch(detail("expensegroup", staff), {"is_archived": True}, format="json")
    add = owner.post(reverse(CATEGORIES), {"group": staff.pk, "name": "Anna"}, format="json")

    assert archive.status_code == add.status_code == 400
    assert "is_archived" in archive.json()
    assert "group" in add.json()


# --- Categories --------------------------------------------------------------------------------


def test_a_new_category_goes_to_the_end_of_its_group(owner, tenant_a):
    marketing = group(tenant_a, "Marketing")

    response = owner.post(
        reverse(CATEGORIES), {"group": marketing.pk, "name": "Ulotki"}, format="json"
    )

    assert response.status_code == 201
    assert response.json()["position"] == marketing.categories.count() - 1


def test_category_names_are_unique_within_their_group(owner, tenant_a):
    marketing = group(tenant_a, "Marketing")
    office = group(tenant_a, "Administracja")

    same_group = owner.post(
        reverse(CATEGORIES), {"group": marketing.pk, "name": "strona internetowa"}, format="json"
    )
    other_group = owner.post(
        reverse(CATEGORIES), {"group": office.pk, "name": "Strona internetowa"}, format="json"
    )

    assert same_group.status_code == 400
    assert same_group.json() == {"name": ["Ta grupa ma już kategorię o tej nazwie."]}
    assert other_group.status_code == 201


def test_a_category_moved_to_another_group_goes_to_its_end(owner, tenant_a):
    office = group(tenant_a, "Administracja")
    category = ExpenseCategory.objects.get(tenant=tenant_a, name="Zdjęcia, sesje i grafiki")

    response = owner.patch(detail("expensecategory", category), {"group": office.pk}, format="json")

    assert response.status_code == 200
    assert [c.name for c in office.categories.order_by("position")][-1] == category.name


def test_a_group_of_another_business_cannot_be_used(owner, tenant_b):
    foreign = group(tenant_b, "Marketing")

    response = owner.post(reverse(CATEGORIES), {"group": foreign.pk, "name": "X"}, format="json")

    assert response.status_code == 400
    assert "group" in response.json()


# --- Order -------------------------------------------------------------------------------------


def test_moving_swaps_neighbours(owner, tenant_a):
    assert move(owner, "expensegroup", group(tenant_a, "Marketing"), "up").status_code == 204
    assert (
        move(owner, "expensegroup", group(tenant_a, "Utrzymanie lokalu"), "up").status_code == 204
    )

    assert group_names(owner) == [
        "Utrzymanie lokalu",
        "Marketing",
        "Akcesoria do pracy",
        "Administracja",
        "Pracownicy",
    ]


def test_moving_skips_archived_items(owner, tenant_a):
    tools = group(tenant_a, "Akcesoria do pracy")
    tools.is_archived = True
    tools.save()

    move(owner, "expensegroup", group(tenant_a, "Marketing"), "up")

    assert group_names(owner) == ["Marketing", "Utrzymanie lokalu", "Administracja", "Pracownicy"]


def test_moving_categories_keeps_them_in_their_group(owner, tenant_a):
    water = ExpenseCategory.objects.get(tenant=tenant_a, name="Woda")

    move(owner, "expensecategory", water, "down")

    names = list(water.group.categories.order_by("position").values_list("name", flat=True))
    assert names[1:4] == ["Prąd", "Ogrzewanie", "Woda"]


def test_moves_are_not_shown_in_the_history(owner, tenant_a):
    marketing = group(tenant_a, "Marketing")
    move(owner, "expensegroup", marketing, "up")
    owner.patch(detail("expensegroup", marketing), {"name": "Reklama"}, format="json")

    entries = owner.get(detail("expensegroup", marketing, "history")).json()

    assert [entry["action"] for entry in entries] == ["changed", "created"]
    assert entries[0]["changes"] == [
        {"field": "name", "label": "Nazwa", "old": "Marketing", "new": "Reklama"}
    ]


def test_an_unknown_direction_is_rejected(owner, tenant_a):
    response = move(owner, "expensegroup", group(tenant_a, "Marketing"), "left")

    assert response.status_code == 400
