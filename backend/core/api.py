"""DRF building blocks for tenant-scoped endpoints (ADR 002).

Every endpoint for a TenantScopedModel uses both:
- ``TenantScopedViewSetMixin`` on the view,
- ``TenantScopedModelSerializer`` as the serializer base class.
``core/tests/test_tenant_isolation.py`` finds such endpoints and tests them automatically.
"""

from collections.abc import Mapping
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.fields import Field
from rest_framework.generics import GenericAPIView
from rest_framework.relations import ManyRelatedField, RelatedField
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from .history import Change, HistoryAction, HistoryEntry, history_entries
from .models import OrderedModel, TenantScopedModel, User
from .ordering import move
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
        return _scoped(fields, self.context)


class TenantScopedSerializer[T](serializers.Serializer[T]):
    """A plain serializer (e.g. for an action's input) whose related fields accept only records
    of the request's tenant, like ``TenantScopedModelSerializer``."""

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        return _scoped(super().get_fields(), self.context)


def _scoped(
    fields: dict[str, Field[Any, Any, Any, Any]], context: Mapping[str, Any]
) -> dict[str, Field[Any, Any, Any, Any]]:
    tenant = request_tenant(context.get("request"))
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


class PartialUpdateMixin[M: TenantScopedModel](GenericAPIView[M]):
    """``PATCH`` without ``PUT``: a client changes only the fields it sends."""

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(serializer.data)

    def perform_update(self, serializer: BaseSerializer[M]) -> None:
        serializer.save()


class HistoryUserSerializer(serializers.Serializer[User]):
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    email = serializers.EmailField()


class HistoryChangeSerializer(serializers.Serializer[Change]):
    field = serializers.CharField()
    # DRF moves declared fields off the class, so this does not replace Field.label.
    label = serializers.CharField()  # type: ignore[assignment]
    old = serializers.CharField(allow_null=True)
    new = serializers.CharField(allow_null=True)


class HistoryEntrySerializer(serializers.Serializer[HistoryEntry]):
    id = serializers.IntegerField()
    date = serializers.DateTimeField()
    action = serializers.ChoiceField(choices=HistoryAction.choices)
    user = HistoryUserSerializer(allow_null=True, help_text="Empty for changes made by the system.")
    by_client = serializers.BooleanField(help_text="Made by the client on the public page.")
    changes = HistoryChangeSerializer(many=True)


class HistoryViewSetMixin[M: TenantScopedModel](GenericAPIView[M]):
    """Adds ``GET <detail>/history/``: the change history of a record.

    The record is found with ``get_object()``, so the view's permissions and tenant filter apply.
    """

    @extend_schema(request=None, responses=HistoryEntrySerializer(many=True), filters=False)
    # A plain list even in a viewset with pages.
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        entries = history_entries(self.get_object())
        return Response([HistoryEntrySerializer(entry).data for entry in entries])


class MoveSerializer(serializers.Serializer[None]):
    direction = serializers.ChoiceField(choices=[("up", "Up"), ("down", "Down")])


class OrderedViewSetMixin[M: OrderedModel](GenericAPIView[M]):
    @extend_schema(request=MoveSerializer, responses={204: None})
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Moves the item up or down among the items shown with it (see ``ordering.move``)."""
        item = self.get_object()
        data = MoveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        move(item, self.siblings(item), data.validated_data["direction"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    def siblings(self, item: M) -> QuerySet[M]:
        """The items the order is kept among."""
        raise NotImplementedError
