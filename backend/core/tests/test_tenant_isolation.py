"""Automatic tenant-isolation tests for every tenant-scoped endpoint (ADR 002).

Endpoints are found in the URLconf, so a new endpoint is covered without writing a new test.
A second check fails when an endpoint for a TenantScopedModel does not use the tenant mixin
or serializer.
"""

from dataclasses import dataclass, field
from typing import Any

import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from model_bakery import baker
from rest_framework import serializers, viewsets
from rest_framework.test import APIClient
from rest_framework.views import APIView

from core.api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import TenantScopedModel
from core.team_api import MembershipViewSet
from tests_support.models import Note
from tests_support.views import NoteCategoryViewSet, NoteViewSet

DETAIL_ACTIONS = {"retrieve", "update", "partial_update", "destroy"}


@dataclass
class Endpoint:
    view: type[Any]
    list_name: str | None = None
    detail_name: str | None = None
    detail_actions: set[str] = field(default_factory=set)
    # Custom detail actions, e.g. ("membership-deactivate", "post").
    extra_detail_routes: list[tuple[str, str]] = field(default_factory=list)

    @property
    def model(self):
        return self.view.queryset.model

    def detail_url(self, obj, name: str | None = None) -> str:
        lookup_field = getattr(self.view, "lookup_field", "pk")
        lookup_kwarg = getattr(self.view, "lookup_url_kwarg", None) or lookup_field
        return reverse(name or self.detail_name, kwargs={lookup_kwarg: getattr(obj, lookup_field)})

    def read_urls(self, obj) -> list[str]:
        urls = [reverse(self.list_name)] if self.list_name else []
        if "retrieve" in self.detail_actions:
            urls.append(self.detail_url(obj))
        return urls


def _walk(patterns, namespace=""):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            inner = f"{namespace}{pattern.namespace}:" if pattern.namespace else namespace
            yield from _walk(pattern.url_patterns, inner)
        elif isinstance(pattern, URLPattern):
            yield pattern, namespace


def api_views():
    """Yield (view class, URL name, {http method: action}, URL pattern) for every DRF view."""
    for pattern, namespace in _walk(get_resolver().url_patterns):
        view = getattr(pattern.callback, "cls", None)
        if view is not None and issubclass(view, APIView):
            name = f"{namespace}{pattern.name}" if pattern.name else None
            yield view, name, getattr(pattern.callback, "actions", None) or {}, pattern


def _is_detail_route(view: type, pattern: URLPattern) -> bool:
    lookup = getattr(view, "lookup_url_kwarg", None) or getattr(view, "lookup_field", "pk")
    return lookup in pattern.pattern.regex.groupindex


def tenant_scoped_endpoints() -> list[Endpoint]:
    found: dict[type, Endpoint] = {}
    for view, name, actions, pattern in api_views():
        if not issubclass(view, TenantScopedViewSetMixin):
            continue
        endpoint = found.setdefault(view, Endpoint(view))
        action_names = set(actions.values())
        if "list" in action_names:
            endpoint.list_name = name
        elif action_names & DETAIL_ACTIONS:
            endpoint.detail_name = name
            endpoint.detail_actions |= action_names & DETAIL_ACTIONS
        elif _is_detail_route(view, pattern):
            endpoint.extra_detail_routes += [(name, method) for method in actions]
    return list(found.values())


def scoping_problems(view: type) -> list[str]:
    """Explain why a view for a tenant-scoped model is not safely scoped (empty list = OK)."""
    queryset = getattr(view, "queryset", None)
    serializer = getattr(view, "serializer_class", None)
    model = queryset.model if queryset is not None else None
    if model is None and serializer is not None:
        model = getattr(getattr(serializer, "Meta", None), "model", None)
    if model is None or not issubclass(model, TenantScopedModel):
        return []
    problems = []
    if not issubclass(view, TenantScopedViewSetMixin):
        problems.append(f"{view.__name__} must use TenantScopedViewSetMixin")
    if queryset is None:
        problems.append(
            f"{view.__name__} must set `queryset`, so isolation tests can find its model"
        )
    if serializer is not None and not issubclass(serializer, TenantScopedModelSerializer):
        problems.append(f"{serializer.__name__} must extend TenantScopedModelSerializer")
    return problems


ENDPOINTS = tenant_scoped_endpoints()


# Fields that may be empty, but not in a row with random values.
FILLED = {"messaging.message": ["client"]}


def make_record(model, tenant):
    return baker.make(model, tenant=tenant, _fill_optional=FILLED.get(model._meta.label_lower, []))


def _ids(response) -> list[int]:
    data = response.json()
    rows = data["results"] if isinstance(data, dict) and "results" in data else data
    return [row["id"] for row in rows]


def test_discovery_finds_tenant_scoped_endpoints():
    views = {endpoint.view for endpoint in ENDPOINTS}

    assert {NoteViewSet, NoteCategoryViewSet, MembershipViewSet} <= views


def test_discovery_finds_custom_detail_actions():
    membership = next(e for e in ENDPOINTS if e.view is MembershipViewSet)

    assert set(membership.extra_detail_routes) == {
        ("membership-activate", "post"),
        ("membership-deactivate", "post"),
        ("membership-history", "get"),
        ("membership-resend-invitation", "post"),
    }


def test_every_endpoint_for_tenant_models_is_scoped():
    problems = [problem for view, *_ in api_views() for problem in scoping_problems(view)]

    assert problems == []


def test_scoping_check_reports_an_unscoped_view():
    class PlainSerializer(serializers.ModelSerializer[Note]):
        class Meta:
            model = Note
            fields = ["id"]

    class UnscopedViewSet(viewsets.ModelViewSet[Note]):
        queryset = Note.objects.all()
        serializer_class = PlainSerializer

    assert scoping_problems(UnscopedViewSet) == [
        "UnscopedViewSet must use TenantScopedViewSetMixin",
        "PlainSerializer must extend TenantScopedModelSerializer",
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=lambda endpoint: endpoint.view.__name__)
class TestEveryTenantScopedEndpoint:
    def test_anonymous_user_is_rejected(self, endpoint, tenant_b):
        obj = make_record(endpoint.model, tenant_b)

        for url in endpoint.read_urls(obj):
            assert APIClient().get(url).status_code in (401, 403), url

    def test_user_without_tenant_is_rejected(self, endpoint, api_client_for, tenant_b):
        obj = make_record(endpoint.model, tenant_b)
        client = api_client_for(None)

        for url in endpoint.read_urls(obj):
            assert client.get(url).status_code == 403, url

    def test_other_tenant_data_is_invisible_and_untouchable(
        self, endpoint, api_client_for, tenant_a, tenant_b
    ):
        own = make_record(endpoint.model, tenant_a)
        other = make_record(endpoint.model, tenant_b)
        client = api_client_for(tenant_a)

        if endpoint.list_name:
            response = client.get(reverse(endpoint.list_name))
            assert response.status_code == 200
            assert own.pk in _ids(response)
            assert other.pk not in _ids(response)

        if endpoint.detail_name:
            url = endpoint.detail_url(other)
            if "retrieve" in endpoint.detail_actions:
                assert client.get(url).status_code == 404
            if "partial_update" in endpoint.detail_actions:
                assert client.patch(url, {}, format="json").status_code == 404
            if "update" in endpoint.detail_actions:
                assert client.put(url, {}, format="json").status_code == 404
            if "destroy" in endpoint.detail_actions:
                assert client.delete(url).status_code == 404

        for name, method in endpoint.extra_detail_routes:
            url = endpoint.detail_url(other, name)
            response = getattr(client, method)(url, {}, format="json")
            assert response.status_code == 404, f"{method.upper()} {url}"

        assert endpoint.model.objects.filter(pk=other.pk).exists()
