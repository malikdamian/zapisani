"""Forms and records past their time, for whoever may remove a client's data (TRT-8)."""

from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from clients.models import Client
from core.api import TenantScopedSerializer, TenantScopedViewSetMixin
from core.models import Perm, Tenant
from core.permissions import HasPerm, current_membership

from .models import HealthConsentWithdrawal
from .retention import DueClient, due_clients, erase_due, open_withdrawals


class PastRetentionSerializer(serializers.Serializer[DueClient]):
    client = serializers.IntegerField(source="client.pk")
    name = serializers.CharField(source="client.__str__")
    data_removed = serializers.SerializerMethodField(
        help_text="She asked to remove her data; these forms were sealed until now."
    )
    last_visit_on = serializers.DateField(allow_null=True)
    forms = serializers.IntegerField(help_text="How many are past their time.")
    records = serializers.IntegerField()
    birth_date_needed = serializers.BooleanField(
        help_text="She signed as a minor. Some may have to stay until her 20th birthday, so the "
        "card needs her full birth date first."
    )

    def get_data_removed(self, row: DueClient) -> bool:
        return row.client.data_removed_at is not None


class WithdrawnConsentSerializer(serializers.Serializer[HealthConsentWithdrawal]):
    client = serializers.IntegerField(source="client.pk")
    name = serializers.CharField(source="client.__str__")
    withdrawn_on = serializers.DateField()


class RetentionSerializer(serializers.Serializer[None]):
    due = PastRetentionSerializer(many=True)
    withdrawn = WithdrawnConsentSerializer(
        many=True, help_text="Clients who took the consent back and still have forms or records."
    )


class EraseSerializer(TenantScopedSerializer[None]):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())


class RetentionViewSet(TenantScopedViewSetMixin[Client], viewsets.GenericViewSet[Client]):
    """``treatments/retention/``."""

    queryset = Client.objects.all()
    permission_classes = [IsAuthenticated, HasPerm(Perm.REMOVE_CLIENT_DATA)]

    def _state(self, tenant: Tenant) -> Response:
        state = {"due": due_clients(tenant), "withdrawn": open_withdrawals(tenant)}
        return Response(RetentionSerializer(state).data)  # type: ignore[arg-type]

    @extend_schema(operation_id="treatments_retention_retrieve", responses=RetentionSerializer)
    def show(self, request: Request) -> Response:
        return self._state(current_membership(request).tenant)

    @extend_schema(
        operation_id="treatments_retention_erase",
        request=EraseSerializer,
        responses=RetentionSerializer,
    )
    def erase(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deletes one client's forms and records that are past their time, with the files and
        the change history. What is still inside the time stays."""
        data = EraseSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        membership = current_membership(request)
        erase_due(data.validated_data["client"], membership.user)
        return self._state(membership.tenant)
