import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.test import RequestFactory

from core import tenancy
from core.models import Membership, Role, Tenant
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
        NoteCategory.objects.for_tenant(None)  # type: ignore[arg-type]


def test_tenant_with_data_cannot_be_deleted(tenant_a):
    NoteCategory.objects.create(tenant=tenant_a, name="A")

    with pytest.raises(ProtectedError):
        tenant_a.delete()


def test_scoped_model_records_timestamps(tenant_a):
    category = NoteCategory.objects.create(tenant=tenant_a, name="A")

    assert category.created_at is not None
    assert category.updated_at is not None


def _run_middleware(user):
    request = RequestFactory().get("/")
    request.user = user
    tenancy.TenantMiddleware(lambda request: HttpResponse())(request)
    return request


def test_middleware_gives_anonymous_user_no_tenant():
    request = _run_middleware(AnonymousUser())

    assert request.tenant is None
    assert request.membership is None


def test_middleware_sets_tenant_from_active_membership(make_member, tenant_a):
    user = make_member(tenant_a, role=Role.MANAGER)

    request = _run_middleware(user)

    assert request.tenant == tenant_a
    assert request.membership.role == Role.MANAGER


@pytest.mark.parametrize("what", ["membership", "tenant", "user"])
def test_middleware_ignores_inactive_membership_tenant_or_user(make_member, tenant_a, what):
    user = make_member(tenant_a)
    if what == "membership":
        Membership.objects.filter(user=user).update(is_active=False)
    elif what == "tenant":
        Tenant.objects.filter(pk=tenant_a.pk).update(is_active=False)
    else:
        user.is_active = False
        user.save()

    assert _run_middleware(user).tenant is None


def test_middleware_uses_oldest_active_membership(make_member, tenant_a, tenant_b):
    user = make_member(tenant_a)
    Membership.objects.create(tenant=tenant_b, user=user, role=Role.STAFF)

    assert _run_middleware(user).tenant == tenant_a


def test_user_can_be_member_of_a_tenant_only_once(make_member, tenant_a):
    user = make_member(tenant_a)

    with pytest.raises(IntegrityError):
        Membership.objects.create(tenant=tenant_a, user=user, role=Role.STAFF)
