"""DRF building blocks for tenant-scoped endpoints (ADR 002).

Every endpoint for a TenantScopedModel uses both:
- ``TenantScopedViewSetMixin`` on the view,
- ``TenantScopedModelSerializer`` as the serializer base class.
``core/tests/test_tenant_isolation.py`` finds such endpoints and tests them automatically.
"""

from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.fields import Field
from rest_framework.generics import GenericAPIView
from rest_framework.relations import ManyRelatedField, RelatedField
from rest_framework.request import Request
from rest_framework.serializers import BaseSerializer

from .models import TenantScopedModel
from .tenancy import request_tenant


class TenantScopedViewSetMixin[M: TenantScopedModel](GenericAPIView[M]):
    """Limits a DRF view to the tenant of the request. Put it before the DRF base class."""

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # Authentication and permission checks run first, so anonymous users still get 403/401.
        super().initial(request, *args, **kwargs)
        if request_tenant(request) is None:
            raise PermissionDenied(_("Your account is not linked to any business."))

    def get_queryset(self) -> QuerySet[M]:
        return super().get_queryset().filter(tenant=request_tenant(self.request))

    def perform_create(self, serializer: BaseSerializer[M]) -> None:
        serializer.save(tenant=request_tenant(self.request))


class TenantScopedModelSerializer[M: TenantScopedModel](serializers.ModelSerializer[M]):
    """Hides the ``tenant`` field and limits related fields to the request's tenant.

    A client therefore can neither choose the tenant nor link to another tenant's record:
    such an id fails validation as "object does not exist".
    """

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        fields.pop("tenant", None)
        tenant = request_tenant(self.context.get("request"))
        for field in fields.values():
            relation = field.child_relation if isinstance(field, ManyRelatedField) else field
            if not isinstance(relation, RelatedField) or relation.queryset is None:
                continue
            if issubclass(relation.queryset.model, TenantScopedModel):
                relation.queryset = (
                    relation.queryset.filter(tenant=tenant)
                    if tenant is not None
                    else relation.queryset.none()
                )
        return fields
