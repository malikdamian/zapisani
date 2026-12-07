"""DRF building blocks for tenant-scoped endpoints (ADR 002).

Every endpoint for a TenantScopedModel uses both:
- ``TenantScopedViewSetMixin`` on the view,
- ``TenantScopedModelSerializer`` as the serializer base class.
``core/tests/test_tenant_isolation.py`` finds such endpoints and tests them automatically.
"""

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.relations import ManyRelatedField, RelatedField

from .models import TenantScopedModel


class TenantScopedViewSetMixin:
    """Limits a DRF view to the tenant of the request. Put it before the DRF base class."""

    def initial(self, request, *args, **kwargs):
        # Authentication and permission checks run first, so anonymous users still get 403/401.
        super().initial(request, *args, **kwargs)
        if getattr(request, "tenant", None) is None:
            raise PermissionDenied(_("Your account is not linked to any business."))

    def get_queryset(self):
        return super().get_queryset().filter(tenant=self.request.tenant)

    def perform_create(self, serializer):
        serializer.save(tenant=self.request.tenant)


class TenantScopedModelSerializer(serializers.ModelSerializer):
    """Hides the ``tenant`` field and limits related fields to the request's tenant.

    A client therefore can neither choose the tenant nor link to another tenant's record:
    such an id fails validation as "object does not exist".
    """

    def get_fields(self):
        fields = super().get_fields()
        fields.pop("tenant", None)
        tenant = self._request_tenant()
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

    def _request_tenant(self):
        request = self.context.get("request")
        return getattr(request, "tenant", None)
