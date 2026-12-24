from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import pytest
from django.db import models
from django.urls import reverse

from core.history import display_value, history_entries
from core.models import Membership, Perm, Role
from tests_support.models import Note, NoteCategory

pytestmark = pytest.mark.django_db


def history(client, membership):
    return client.get(reverse("membership-history", kwargs={"pk": membership.pk}))


def changes(entry) -> dict[str, tuple[str | None, str | None]]:
    return {change["label"]: (change["old"], change["new"]) for change in entry["changes"]}


@pytest.fixture
def owner_client(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def test_history_shows_who_changed_what(owner_client, tenant_a):
    invited = owner_client.post(
        reverse("membership-list"), {"email": "ewa@example.com", "role": "staff"}, format="json"
    )
    membership = Membership.objects.get(pk=invited.json()["id"])
    owner_client.patch(
        reverse("membership-detail", kwargs={"pk": membership.pk}),
        {"role": "manager"},
        format="json",
    )

    entries = history(owner_client, membership).json()

    assert [entry["action"] for entry in entries] == ["changed", "created"]
    assert {entry["user"]["email"] for entry in entries} == {owner_client.user.email}
    assert changes(entries[0]) == {
        "Rola": ("Pracownik", "Menedżer"),
        "Nadane uprawnienia": (
            None,
            "Podgląd finansów, Zarządzanie finansami, Podgląd zarobków wszystkich osób, "
            "Podgląd własnych zarobków, Edycja własnego grafiku, "
            "Podgląd grafików wszystkich osób, Edycja grafików wszystkich osób, "
            "Zarządzanie zespołem i uprawnieniami, "
            "Zarządzanie usługami, Zarządzanie ustawieniami, Eksport danych, Obsługa kasy, "
            "Rozliczanie wizyt i vouchery, Podgląd wizyt wszystkich osób i klientów, "
            "Zarządzanie klientami, Zapisywanie i zmiana własnych wizyt, "
            "Zapisywanie i zmiana wizyt wszystkich osób, Zapisywanie wizyt mimo ostrzeżeń, "
            "Poprawianie zakończonych wizyt, Zarządzanie SMS i e-mailami, "
            "Karty i zapisy zabiegów",
        ),
    }
    assert changes(entries[1]) == {
        "Użytkownik": (None, "ewa@example.com"),
        "Rola": (None, "Pracownik"),
    }


def test_permission_changes_show_the_flags_given_and_taken_away(
    owner_client, make_member, tenant_a
):
    membership = Membership.objects.get(user=make_member(tenant_a, role=Role.RECEPTION))
    membership.set_permissions({*membership.permissions, Perm.VIEW_FINANCE} - {Perm.CASH_DESK})
    membership.save()

    latest = history(owner_client, membership).json()[0]

    assert changes(latest) == {
        "Nadane uprawnienia": (None, "Podgląd finansów"),
        "Odebrane uprawnienia": (None, "Obsługa kasy"),
    }


def test_changes_made_by_the_system_have_no_author(owner_client, make_member, tenant_a):
    membership = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    membership.is_active = False
    membership.save()

    latest = history(owner_client, membership).json()[0]

    assert latest["user"] is None
    assert changes(latest) == {"Aktywny": ("Tak", "Nie")}


def test_saves_without_visible_changes_are_left_out(owner_client, make_member, tenant_a):
    membership = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    membership.save()

    assert [entry["action"] for entry in history(owner_client, membership).json()] == ["created"]


@pytest.mark.parametrize("role, status", [(Role.MANAGER, 200), (Role.RECEPTION, 403)])
def test_history_needs_the_permission_to_view_the_record(role, status, api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=role)
    membership = Membership.objects.get(user=client.user)

    assert history(client, membership).status_code == status


def test_related_records_are_shown_by_name(tenant_a):
    note = Note.objects.create(tenant=tenant_a, title="Old")
    note.title = "New"
    note.category = NoteCategory.objects.create(tenant=tenant_a, name="Hair")
    note.save()

    latest = history_entries(note)[0]

    assert [(change.label, change.old, change.new) for change in latest.changes] == [
        ("Title", "Old", "New"),
        ("Category", None, str(note.category)),
    ]


def field(model_field: models.Field[Any, Any]) -> models.Field[Any, Any]:
    model_field.set_attributes_from_name("value")
    return model_field


@pytest.mark.parametrize(
    "model_field, value, expected",
    [
        (
            models.DateTimeField(),
            datetime.fromisoformat("2026-12-04T23:30:00+00:00"),
            "05.12.2026 00:30",
        ),
        (models.DateField(), date(2026, 12, 4), "04.12.2026"),
        (models.DecimalField(), Decimal("1234.5"), "1\xa0234,50"),
        (models.BooleanField(), False, "Nie"),
        (models.CharField(), "", None),
    ],
)
def test_values_are_written_for_people(model_field, value, expected):
    instance = cast(Any, SimpleNamespace(value=value))

    assert display_value(field(model_field), instance) == expected


def test_admin_shows_the_history_of_a_membership(admin_client, make_member, tenant_a):
    membership = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    membership.role = Role.RECEPTION
    membership.save()

    response = admin_client.get(reverse("admin:core_membership_history", args=[membership.pk]))

    assert response.status_code == 200
    assert "Historia zmian" in response.content.decode()
