"""Fixtures shared by all backend tests."""

import itertools

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from core.models import Membership, Role, Tenant, User
from core.tests.helpers import DEFAULT_PASSWORD

_user_numbers = itertools.count(1)


@pytest.fixture
def tenant_a(db):
    return Tenant.objects.create(name="Salon A", slug="salon-a")


@pytest.fixture
def tenant_b(db):
    return Tenant.objects.create(name="Salon B", slug="salon-b")


@pytest.fixture(autouse=True)
def _media_root(settings, tmp_path):
    """Uploaded files go to a temporary folder."""
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture(autouse=True)
def _clear_cache():
    """Login lockout counters and throttles live in the cache; start every test clean."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def make_member(db, django_user_model):
    """Factory: ``make_member(tenant, role=..., permissions=...)`` creates a user with a membership.

    ``permissions`` replaces the role defaults.
    """

    def make(tenant, role=Role.OWNER, password=DEFAULT_PASSWORD, permissions=None, **user_fields):
        user = django_user_model.objects.create_user(
            email=user_fields.pop("email", f"user{next(_user_numbers)}@example.com"),
            password=password,
            **user_fields,
        )
        if tenant is not None:
            membership = Membership(tenant=tenant, user=user, role=role)
            if permissions is not None:
                membership.set_permissions(permissions)
            membership.save()
        return user

    return make


class MemberClient(APIClient):
    user: User


@pytest.fixture
def api_client_for(make_member):
    """Factory for logged-in API clients.

    ``api_client_for(tenant)`` is an owner of that tenant (pass ``role=`` and ``permissions=``
    for someone else);
    ``api_client_for(None)`` is a user that belongs to no tenant. ``client.user`` is the user.
    """

    def make(tenant, role=Role.OWNER, permissions=None):
        user = make_member(tenant, role=role, permissions=permissions)
        client = MemberClient()
        client.force_login(user)
        client.user = user
        return client

    return make
