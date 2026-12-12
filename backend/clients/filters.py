from typing import Any

from django.db.models import QuerySet
from django.http import HttpRequest
from django_filters import rest_framework as filters

from core.tenancy import request_tenant

from .models import Client, ClientTag
from .text import normalise_phone, search


def tenant_tags(request: HttpRequest | None) -> QuerySet[ClientTag]:
    tenant = request_tenant(request)
    return ClientTag.objects.none() if tenant is None else ClientTag.objects.for_tenant(tenant)


# django-filter has no type hints.
class ClientFilter(filters.FilterSet):  # type: ignore[misc]
    search = filters.CharFilter(
        method="filter_search",
        label="Words of the name or e-mail (case and Polish characters ignored), or digits of "
        "the phone in any place",
    )
    tag = filters.ModelMultipleChoiceFilter(
        field_name="tags", queryset=tenant_tags, conjoined=True, label="Clients with all tags"
    )
    has_alert = filters.BooleanFilter(method="filter_has_alert")
    is_archived = filters.BooleanFilter()
    phone = filters.CharFilter(
        method="filter_phone", label="Clients with exactly this number, in any format"
    )
    ids = filters.BaseInFilter(field_name="id", label="Only these clients, e.g. 1,2,3")
    ordering = filters.OrderingFilter(fields=["last_name", "first_name", "created_at"])

    class Meta:
        model = Client
        fields: list[str] = []

    def filter_search(self, queryset: QuerySet[Client], name: str, value: str) -> Any:
        return search(queryset, value)

    def filter_has_alert(self, queryset: QuerySet[Client], name: str, value: bool) -> Any:
        return queryset.exclude(alert="") if value else queryset.filter(alert="")

    def filter_phone(self, queryset: QuerySet[Client], name: str, value: str) -> Any:
        try:
            phone = normalise_phone(value)
        except ValueError:
            return queryset.none()
        return queryset.filter(phone=phone) if phone else queryset.none()
