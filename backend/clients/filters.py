from typing import Any

from django.db.models import F, OuterRef, QuerySet, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpRequest
from django_filters import rest_framework as filters

from core.tenancy import request_tenant

from .models import Client, ClientConsent, ClientTag, ConsentChannel, ConsentPurpose
from .text import normalise_phone, search


def tenant_tags(request: HttpRequest | None) -> QuerySet[ClientTag]:
    tenant = request_tenant(request)
    return ClientTag.objects.none() if tenant is None else ClientTag.objects.for_tenant(tenant)


# django-filter has no type hints.
class NullsLastOrdering(filters.OrderingFilter):  # type: ignore[misc]
    """Clients without a visit go last, whichever way the dates are sorted."""

    def filter(self, queryset: QuerySet[Client], value: Any) -> QuerySet[Client]:
        if not value:
            return queryset
        ordering = []
        for param in value:
            name = self.get_ordering_value(param)
            field = F(name.removeprefix("-"))
            descending = name.startswith("-")
            ordering.append(
                field.desc(nulls_last=True) if descending else field.asc(nulls_last=True)
            )
        return queryset.order_by(*ordering, "pk")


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
    sms_marketing = filters.BooleanFilter(
        method="filter_sms_marketing",
        label="Whether the client agrees to promotions by SMS; never asked counts as no",
    )
    is_archived = filters.BooleanFilter()
    phone = filters.CharFilter(
        method="filter_phone", label="Clients with exactly this number, in any format"
    )
    ids = filters.BaseInFilter(field_name="id", label="Only these clients, e.g. 1,2,3")
    ordering = NullsLastOrdering(
        fields=["last_name", "first_name", "created_at", "last_visit_at", "next_visit_at"]
    )

    class Meta:
        model = Client
        fields: list[str] = []

    def filter_search(self, queryset: QuerySet[Client], name: str, value: str) -> Any:
        return search(queryset, value)

    def filter_has_alert(self, queryset: QuerySet[Client], name: str, value: bool) -> Any:
        return queryset.exclude(alert="") if value else queryset.filter(alert="")

    def filter_sms_marketing(self, queryset: QuerySet[Client], name: str, value: bool) -> Any:
        newest = ClientConsent.objects.filter(
            client=OuterRef("pk"), channel=ConsentChannel.SMS, purpose=ConsentPurpose.MARKETING
        ).order_by("-recorded_at", "-pk")
        agrees = Coalesce(Subquery(newest.values("granted")[:1]), False)
        return queryset.alias(agrees=agrees).filter(agrees=value)

    def filter_phone(self, queryset: QuerySet[Client], name: str, value: str) -> Any:
        try:
            phone = normalise_phone(value)
        except ValueError:
            return queryset.none()
        return queryset.filter(phone=phone) if phone else queryset.none()
