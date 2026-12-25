"""Add-ons: extras to a service with their own price and time (ADD-1)."""

from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import mixins, serializers, viewsets
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryViewSetMixin,
    OrderedViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.ordering import next_position
from core.permissions import current_membership

from .models import AddOn, Service
from .services_api import DURATION_STEP, MAX_DURATION
from .stations_api import STATION_PERMISSIONS


class AddOnSerializer(TenantScopedModelSerializer[AddOn]):
    services = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Service.objects.all(),
        allow_empty=False,
        help_text="The services it fits, at least one. Saving sends the full list.",
    )

    class Meta:
        model = AddOn
        fields = [
            "id",
            "name",
            "price",
            "extra_minutes",
            "vat_rate",
            "services",
            "position",
            "is_archived",
        ]
        read_only_fields = ["position"]
        extra_kwargs = {
            "price": {"min_value": Decimal(0)},
            "extra_minutes": {
                "min_value": 0,
                "max_value": MAX_DURATION,
                "help_text": "In steps of 5 minutes; 0 when the visit does not get longer.",
            },
        }

    def validate_extra_minutes(self, minutes: int) -> int:
        if minutes % DURATION_STEP:
            raise serializers.ValidationError(_("Enter the length in steps of 5 minutes."))
        return minutes

    def validate_services(self, services: list[Service]) -> list[Service]:
        kept = set(self.instance.services.all()) if self.instance else set()
        gone = sorted(service.name for service in set(services) - kept if service.is_archived)
        if gone:
            raise serializers.ValidationError(
                _("%(name)s is archived.") % {"name": ", ".join(gone)}
            )
        return services

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        add_on = self.instance
        if attrs.get("is_archived", add_on.is_archived if add_on else False):
            return attrs
        same_name = AddOn.objects.for_tenant(
            current_membership(self.context["request"]).tenant
        ).filter(is_archived=False, name__iexact=attrs.get("name", add_on.name if add_on else ""))
        if add_on is not None:
            same_name = same_name.exclude(pk=add_on.pk)
        if same_name.exists():
            raise serializers.ValidationError(
                {"name": _("An add-on with this name already exists.")}
            )
        return attrs


class AddOnViewSet(
    TenantScopedViewSetMixin[AddOn],
    HistoryViewSetMixin[AddOn],
    PartialUpdateMixin[AddOn],
    OrderedViewSetMixin[AddOn],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[AddOn],
):
    """The "Dodatki" tab of Usługi, archived ones too. A change does not touch visits already
    booked: they keep the name, the price and the minutes."""

    queryset = AddOn.objects.prefetch_related("services")
    serializer_class = AddOnSerializer
    permission_classes = STATION_PERMISSIONS

    @transaction.atomic
    def perform_create(self, serializer: BaseSerializer[AddOn]) -> None:
        tenant = current_membership(self.request).tenant
        serializer.save(tenant=tenant, position=next_position(AddOn.objects.for_tenant(tenant)))

    @transaction.atomic
    def perform_update(self, serializer: BaseSerializer[AddOn]) -> None:
        serializer.save()

    def siblings(self, item: AddOn) -> QuerySet[AddOn]:
        return AddOn.objects.for_tenant(item.tenant)
