import pytest
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.test import RequestFactory

from core import tenancy
from core.models import Tenant
from tests_support.models import NoteCategory

pytestmark = pytest.mark.django_db


def test_tenant_defaults():
    tenant = Tenant.objects.create(name="Salon", slug="salon")

    assert tenant.time_zone == "Europe/Warsaw"
    assert tenant.currency == "PLN"
    assert tenant.settings == {}
    assert tenant.is_active


def test_tenant_rejects_unknown_time_zone():
    tenant = Tenant(name="Salon", slug="salon", time_zone="Mars/Olympus")

    with pytest.raises(ValidationError) as error:
        tenant.full_clean()

    assert "time_zone" in error.value.message_dict


def test_for_tenant_returns_only_that_tenants_rows(tenant_a, tenant_b):
    own = NoteCategory.objects.create(tenant=tenant_a, name="A")
    NoteCategory.objects.create(tenant=tenant_b, name="B")

    assert list(NoteCategory.objects.for_tenant(tenant_a)) == [own]


def test_for_tenant_requires_a_tenant():
    with pytest.raises(ValueError):
        NoteCategory.objects.for_tenant(None)


def test_tenant_with_data_cannot_be_deleted(tenant_a):
    NoteCategory.objects.create(tenant=tenant_a, name="A")

    with pytest.raises(ProtectedError):
        tenant_a.delete()


def test_scoped_model_records_timestamps(tenant_a):
    category = NoteCategory.objects.create(tenant=tenant_a, name="A")

    assert category.created_at is not None
    assert category.updated_at is not None


def test_middleware_sets_no_tenant_until_membership_exists():
    request = RequestFactory().get("/")

    tenancy.TenantMiddleware(lambda request: HttpResponse())(request)

    assert request.tenant is None
