"""Behaviour of TenantScopedViewSetMixin and TenantScopedModelSerializer, on test-only endpoints."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests_support.models import Note, NoteCategory
from tests_support.serializers import NoteSerializer

pytestmark = pytest.mark.django_db


def test_list_shows_only_own_tenant_rows(api_client_for, tenant_a, tenant_b):
    own = NoteCategory.objects.create(tenant=tenant_a, name="A")
    NoteCategory.objects.create(tenant=tenant_b, name="B")

    response = api_client_for(tenant_a).get(reverse("notecategory-list"))

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [own.pk]


def test_create_uses_request_tenant_and_ignores_tenant_from_client(
    api_client_for, tenant_a, tenant_b
):
    response = api_client_for(tenant_a).post(
        reverse("note-list"), {"title": "Note", "tenant": tenant_b.pk}, format="json"
    )

    assert response.status_code == 201
    assert "tenant" not in response.json()
    assert Note.objects.get(pk=response.json()["id"]).tenant == tenant_a


def test_update_cannot_move_a_record_to_another_tenant(api_client_for, tenant_a, tenant_b):
    note = Note.objects.create(tenant=tenant_a, title="Note")

    response = api_client_for(tenant_a).patch(
        reverse("note-detail", kwargs={"pk": note.pk}), {"tenant": tenant_b.pk}, format="json"
    )

    assert response.status_code == 200
    note.refresh_from_db()
    assert note.tenant == tenant_a


def test_can_link_to_own_tenant_record(api_client_for, tenant_a):
    category = NoteCategory.objects.create(tenant=tenant_a, name="A")

    response = api_client_for(tenant_a).post(
        reverse("note-list"),
        {"title": "Note", "category": category.pk, "tags": [category.pk]},
        format="json",
    )

    assert response.status_code == 201


def test_cannot_link_to_other_tenant_record(api_client_for, tenant_a, tenant_b):
    other = NoteCategory.objects.create(tenant=tenant_b, name="B")

    response = api_client_for(tenant_a).post(
        reverse("note-list"), {"title": "Note", "category": other.pk}, format="json"
    )

    assert response.status_code == 400
    assert "category" in response.json()
    assert not Note.objects.exists()


def test_cannot_link_many_to_other_tenant_records(api_client_for, tenant_a, tenant_b):
    other = NoteCategory.objects.create(tenant=tenant_b, name="B")

    response = api_client_for(tenant_a).post(
        reverse("note-list"), {"title": "Note", "tags": [other.pk]}, format="json"
    )

    assert response.status_code == 400
    assert "tags" in response.json()


def test_serializer_without_request_links_to_nothing(tenant_a):
    category = NoteCategory.objects.create(tenant=tenant_a, name="A")

    serializer = NoteSerializer(data={"title": "Note", "category": category.pk})

    assert not serializer.is_valid()
    assert "category" in serializer.errors


def test_user_without_tenant_gets_403(api_client_for):
    response = api_client_for(None).get(reverse("note-list"))

    assert response.status_code == 403


def test_anonymous_user_is_rejected():
    response = APIClient().get(reverse("note-list"))

    assert response.status_code in (401, 403)
