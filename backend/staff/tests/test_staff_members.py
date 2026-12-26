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
        "bookable_online": False,
        "photo_version": "",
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


# --- Adding with an invitation ----------------------------------------------------------------


def invitation(email="Ewa@Example.com", role="reception"):
    return {"email": email, "role": role}


def test_adding_with_an_invitation_creates_and_links_the_account(owner, tenant_a, mailoutbox):
    response = owner.post(
        reverse(MEMBERS),
        {"first_name": "Ewa", "last_name": "Nowak", "invitation": invitation()},
        format="json",
    )

    assert response.status_code == 201
    person = StaffMember.objects.get()
    account = person.membership
    assert account is not None
    assert response.json()["membership"] == account.pk
    assert "invitation" not in response.json()
    assert (account.tenant, account.role, account.user.email) == (
        tenant_a,
        Role.RECEPTION,
        "ewa@example.com",
    )
    assert (account.user.first_name, account.user.last_name) == ("Ewa", "Nowak")
    assert not account.user.has_usable_password()
    assert [mail.to for mail in mailoutbox] == [["ewa@example.com"]]


@pytest.mark.parametrize("accepted", [True, False])
def test_an_account_in_the_business_is_linked_without_a_second_invitation(
    owner, make_member, tenant_a, mailoutbox, accepted
):
    user = make_member(tenant_a, role=Role.STAFF, email="ewa@example.com")
    if not accepted:
        user.set_unusable_password()
        user.save()
    account = Membership.objects.get(user=user)

    response = owner.post(
        reverse(MEMBERS),
        {"first_name": "Ewa", "invitation": invitation(role="manager")},
        format="json",
    )

    assert response.status_code == 201
    assert StaffMember.objects.get().membership == account
    account.refresh_from_db()
    assert account.role == Role.STAFF
    assert Membership.objects.filter(user=user).count() == 1
    assert mailoutbox == []


def test_a_person_without_an_account_is_invited_later(owner, tenant_a, mailoutbox):
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa", last_name="Nowak")

    response = owner.patch(detail(person), {"invitation": invitation()}, format="json")

    assert response.status_code == 200
    person.refresh_from_db()
    assert person.membership is not None
    assert person.membership.user.get_full_name() == "Ewa Nowak"
    assert len(mailoutbox) == 1


def test_a_user_of_another_business_gets_an_account_here(
    owner, make_member, tenant_a, tenant_b, mailoutbox
):
    user = make_member(tenant_b, role=Role.MANAGER, email="ewa@example.com")

    response = owner.post(
        reverse(MEMBERS), {"first_name": "Ewa", "invitation": invitation()}, format="json"
    )

    assert response.status_code == 201
    account = StaffMember.objects.get().membership
    assert account is not None
    assert (account.user, account.tenant) == (user, tenant_a)
    assert user.has_usable_password()
    assert len(mailoutbox) == 1


@pytest.mark.parametrize("case", ["with_account", "has_account", "deactivated", "linked"])
def test_an_invitation_that_cannot_be_used(owner, make_member, tenant_a, mailoutbox, case):
    account = Membership.objects.get(
        user=make_member(tenant_a, role=Role.STAFF, email="ewa@example.com")
    )
    person = StaffMember.objects.create(tenant=tenant_a, first_name="Ola")
    data = {"invitation": invitation()}
    if case == "with_account":
        data["membership"] = account.pk
    elif case == "has_account":
        person.membership = account
        person.save()
        data["invitation"] = invitation(email="new@example.com")
    elif case == "deactivated":
        account.is_active = False
        account.save()
    else:
        StaffMember.objects.create(tenant=tenant_a, first_name="Ewa", membership=account)

    response = owner.patch(detail(person), data, format="json")

    errors = {
        "with_account": {
            "invitation": ["Wybierz istniejące konto albo wyślij zaproszenie, nie oba naraz."]
        },
        "has_account": {"invitation": ["Ta osoba ma już konto w aplikacji."]},
        "deactivated": {"invitation": {"email": ["To konto jest nieaktywne."]}},
        "linked": {"invitation": {"email": ["To konto jest już połączone z inną osobą."]}},
    }
    assert (response.status_code, response.json()) == (400, errors[case])
    assert Membership.objects.count() == 2
    assert mailoutbox == []


def test_an_invitation_gives_only_permissions_the_inviter_has(api_client_for, tenant_a, mailoutbox):
    manager = api_client_for(tenant_a, role=Role.MANAGER, permissions=[Perm.MANAGE_STAFF])

    response = manager.post(
        reverse(MEMBERS),
        {"first_name": "Ewa", "invitation": invitation(role="manager")},
        format="json",
    )

    assert response.status_code == 403
    assert not StaffMember.objects.exists()
    assert Membership.objects.count() == 1
    assert mailoutbox == []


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
        (Role.STAFF, [Perm.CASH_DESK], False),
    ],
)
def test_a_flag_reads_people_and_changes_need_manage_staff(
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


def test_without_a_flag_a_person_reads_only_her_own_row(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.STAFF)
    own = StaffMember.objects.create(
        tenant=tenant_a, first_name="Ola", membership=Membership.objects.get(user=client.user)
    )
    other = StaffMember.objects.create(tenant=tenant_a, first_name="Ewa")

    assert [row["id"] for row in client.get(reverse(MEMBERS)).json()] == [own.pk]
    assert client.get(detail(own)).status_code == 200
    assert client.get(detail(other)).status_code == 404
    assert client.get(detail(own, "history")).status_code == 403
    assert client.patch(detail(own), {"first_name": "X"}, format="json").status_code == 403
