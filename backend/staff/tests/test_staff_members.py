import pytest
from django.urls import reverse

from core.models import Membership, Perm, Role
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

MEMBERS = "staffmember-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def detail(member, action="detail"):
    return reverse(f"staffmember-{action}", kwargs={"pk": member.pk})


def test_a_person_is_added_without_an_account(owner, tenant_a):
    response = owner.post(reverse(MEMBERS), {"first_name": "Ola"}, format="json")

    assert response.status_code == 201
    assert response.json() | {"id": None} == {
        "id": None,
        "first_name": "Ola",
        "last_name": "",
        "is_active": True,
        "membership": None,
        "color": "#FFC9C9",
        "takes_bookings": True,
        "position": 0,
        "services": [],
        "stations": [],
    }
    assert StaffMember.objects.get().tenant == tenant_a


def test_a_person_can_be_linked_to_an_account(owner, make_member, tenant_a):
    account = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))

    response = owner.post(
        reverse(MEMBERS),
        {"first_name": "Ewa", "last_name": "Nowak", "membership": account.pk},
        format="json",
    )

    assert response.status_code == 201
    assert StaffMember.objects.get().membership == account


def test_an_account_belongs_to_one_person(owner, make_member, tenant_a):
    account = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    linked = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa", membership=account)
    other = StaffMember.objects.create(tenant=tenant_a, first_name="Ola")

    added = owner.post(
        reverse(MEMBERS), {"first_name": "X", "membership": account.pk}, format="json"
    )
    changed = owner.patch(detail(other), {"membership": account.pk}, format="json")
    kept = owner.patch(
        detail(linked), {"membership": account.pk, "last_name": "Nowak"}, format="json"
    )

    error = {"membership": ["To konto jest już połączone z inną osobą."]}
    assert (added.status_code, added.json()) == (400, error)
    assert (changed.status_code, changed.json()) == (400, error)
    assert kept.status_code == 200


@pytest.mark.parametrize("state", ["invited", "deactivated"])
def test_only_active_accepted_accounts_can_be_linked(owner, make_member, tenant_a, state):
    user = make_member(tenant_a, role=Role.STAFF)
    account = Membership.objects.get(user=user)
    if state == "invited":
        user.set_unusable_password()
        user.save()
    else:
        account.is_active = False
        account.save()

    response = owner.post(
        reverse(MEMBERS), {"first_name": "X", "membership": account.pk}, format="json"
    )

    assert response.status_code == 400
    assert response.json() == {
        "membership": ["Można połączyć tylko aktywne konto osoby, która przyjęła zaproszenie."]
    }


def test_a_linked_account_is_kept_after_it_is_deactivated(owner, make_member, tenant_a):
    account = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa", membership=account)
    account.is_active = False
    account.save()

    response = owner.patch(
        detail(person), {"membership": account.pk, "last_name": "Nowak"}, format="json"
    )

    assert response.status_code == 200


def test_an_account_of_another_business_cannot_be_linked(owner, make_member, tenant_b):
    account = Membership.objects.get(user=make_member(tenant_b, role=Role.STAFF))

    response = owner.post(
        reverse(MEMBERS), {"first_name": "X", "membership": account.pk}, format="json"
    )

    assert response.status_code == 400
    assert "membership" in response.json()


def test_a_person_is_deactivated_not_deleted(owner, tenant_a):
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ola")

    assert owner.patch(detail(person), {"is_active": False}, format="json").status_code == 200
    assert owner.delete(detail(person)).status_code == 405
    assert owner.put(detail(person), {"first_name": "Ola"}, format="json").status_code == 405
    person.refresh_from_db()
    assert not person.is_active


def test_the_history_shows_changes(owner, tenant_a):
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ola")
    owner.patch(detail(person), {"last_name": "Wiśniewska", "is_active": False}, format="json")

    entries = owner.get(detail(person, "history")).json()

    assert [entry["action"] for entry in entries] == ["changed", "created"]
    assert {change["label"]: change["new"] for change in entries[0]["changes"]} == {
        "Nazwisko": "Wiśniewska",
        "Aktywna": "Nie",
    }


@pytest.mark.parametrize(
    "role, permissions, allowed",
    [
        (Role.MANAGER, None, True),
        (Role.RECEPTION, [Perm.MANAGE_STAFF], True),
        (Role.MANAGER, [Perm.VIEW_FINANCE, Perm.VIEW_ALL_EARNINGS], False),
        (Role.STAFF, None, False),
    ],
)
def test_everyone_reads_people_and_changes_need_manage_staff(
    role, permissions, allowed, api_client_for, tenant_a
):
    client = api_client_for(tenant_a, role=role, permissions=permissions)
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ola")

    reads = [
        client.get(reverse(MEMBERS)),
        client.get(detail(person)),
        client.get(detail(person, "history")),
    ]
    changes = [
        client.post(reverse(MEMBERS), {"first_name": "Ewa"}, format="json"),
        client.patch(detail(person), {"is_active": False}, format="json"),
        client.post(detail(person, "move"), {"direction": "down"}, format="json"),
    ]

    assert {response.status_code for response in reads} == {200}
    assert {response.status_code for response in changes} == ({200, 201, 204} if allowed else {403})
