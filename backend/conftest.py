"""Fixtures shared by all backend tests."""

import itertools

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from core.models import Membership, Role, Tenant
from core.tests.helpers import DEFAULT_PASSWORD

_user_numbers = itertools.count(1)


@pytest.fixture
def tenant_a(db):
    return Tenant.objects.create(name="Salon A", slug="salon-a")


@pytest.fixture
def tenant_b(db):
    return Tenant.objects.create(name="Salon B", slug="salon-b")


@pytest.fixture(autouse=True)
def _clear_cache():
    """Login lockout counters and throttles live in the cache; start every test clean."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def make_member(db, django_user_model):
    """Factory: ``make_member(tenant, role=..., password=...)`` creates a user with a membership."""

    def make(tenant, role=Role.OWNER, password=DEFAULT_PASSWORD, **user_fields):
        user = django_user_model.objects.create_user(
            email=user_fields.pop("email", f"user{next(_user_numbers)}@example.com"),
            password=password,
            **user_fields,
        )
        if tenant is not None:
            Membership.objects.create(tenant=tenant, user=user, role=role)
        return user

    return make


@pytest.fixture
def api_client_for(make_member):
    """Factory for logged-in API clients.

    ``api_client_for(tenant)`` is an owner of that tenant (pass ``role=`` for another role);
    ``api_client_for(None)`` is a user that belongs to no tenant. ``client.user`` is the user.
    """

    def make(tenant, role=Role.OWNER):
        user = make_member(tenant, role=role)
        client = APIClient()
        client.force_login(user)
        client.user = user
        return client

    return make
