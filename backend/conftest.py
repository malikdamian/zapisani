"""Fixtures shared by all backend tests."""

import itertools

import pytest
from rest_framework.test import APIClient

from core.models import Tenant

_user_numbers = itertools.count(1)


@pytest.fixture
def tenant_a(db):
    return Tenant.objects.create(name="Salon A", slug="salon-a")


@pytest.fixture
def tenant_b(db):
    return Tenant.objects.create(name="Salon B", slug="salon-b")


@pytest.fixture
def user_tenants(monkeypatch):
    """Maps user id -> tenant for the request tenant resolver.

    Replaces ``core.tenancy.resolve_tenant`` until FND-4 (#5) reads the tenant from Membership.
    """
    mapping = {}

    def resolve(request):
        user = getattr(request, "user", None)
        return mapping.get(getattr(user, "pk", None))

    monkeypatch.setattr("core.tenancy.resolve_tenant", resolve)
    return mapping


@pytest.fixture
def api_client_for(db, user_tenants, django_user_model):
    """Factory for logged-in API clients.

    ``api_client_for(tenant)`` works on that tenant;
    ``api_client_for(None)`` is a user that belongs to no tenant.
    """

    def make(tenant):
        user = django_user_model.objects.create_user(
            email=f"user{next(_user_numbers)}@example.com", password="test-pass-123"
        )
        if tenant is not None:
            user_tenants[user.pk] = tenant
        client = APIClient()
        client.force_login(user)
        return client

    return make
