"""Station types and their stations (SVC-1). Every member reads; changes need manage_services."""

from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryViewSetMixin,
    OrderedViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.ordering import next_position
from core.permissions import HasPerm, current_membership

from .models import Resource, ResourceType, Service
from .stations import MAX_UNITS, rename_units, set_unit_count

STATION_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(write=Perm.MANAGE_SERVICES),
]


class StationSerializer(TenantScopedModelSerializer[Resource]):
    class Meta:
        model = Resource
        fields = ["id", "resource_type", "name", "is_archived"]
        read_only_fields = ["resource_type", "is_archived"]

    def validate_name(self, name: str) -> str:
        if self.instance is not None:
            same_name = self.instance.resource_type.units.filter(
                is_archived=False, name__iexact=name
            ).exclude(pk=self.instance.pk)
            if same_name.exists():
                raise serializers.ValidationError(
                    _("This station type already has a station with this name.")
                )
        return name


class StationTypeServiceSerializer(TenantScopedModelSerializer[Service]):
    class Meta:
        model = Service
        fields = ["id", "name"]


class StationTypeSerializer(TenantScopedModelSerializer[ResourceType]):
    count = serializers.IntegerField(
        source="unit_count",
        min_value=1,
        max_value=MAX_UNITS,
        required=False,
        help_text="Number of active stations (1 when a type is added). A higher number adds "
        "stations, a lower one archives the last ones.",
    )
    units = StationSerializer(
        many=True, read_only=True, source="active_units", help_text="Active stations."
    )
    services = StationTypeServiceSerializer(
        many=True,
        read_only=True,
        source="active_services",
        help_text="Active services that need this station type.",
    )

    class Meta:
        model = ResourceType
        fields = ["id", "name", "position", "is_archived", "count", "units", "services"]
        read_only_fields = ["position"]

    def validate_is_archived(self, is_archived: bool) -> bool:
        station_type = self.instance
        if (
            is_archived
            and station_type is not None
            and not station_type.is_archived
            and station_type.services.filter(is_archived=False).exists()
        ):
            raise serializers.ValidationError(
                _("Active services need this station type. Change their station first.")
            )
        return is_archived

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = ResourceType.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A station type with this name already exists."))
        return name

    def create(self, validated_data: dict[str, Any]) -> ResourceType:
        count = validated_data.pop("unit_count", 1)
        with transaction.atomic():
            station_type = super().create(validated_data)
            set_unit_count(station_type, count)
        return station_type

    def update(self, instance: ResourceType, validated_data: dict[str, Any]) -> ResourceType:
        count = validated_data.pop("unit_count", None)
        old_name = instance.name
        with transaction.atomic():
            station_type = super().update(instance, validated_data)
            if station_type.name != old_name:
                rename_units(station_type, old_name)
            if count is not None:
                set_unit_count(station_type, count)
        # The instance holds the units prefetched before the change.
        return ResourceType.objects.prefetch_related("units", "services").get(pk=station_type.pk)


class StationTypeViewSet(
    TenantScopedViewSetMixin[ResourceType],
    HistoryViewSetMixin[ResourceType],
    PartialUpdateMixin[ResourceType],
    OrderedViewSetMixin[ResourceType],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ResourceType],
):
    """Station types with their active stations, in the order people set. Archived, never
    deleted."""

    queryset = ResourceType.objects.prefetch_related("units", "services")
    serializer_class = StationTypeSerializer
    permission_classes = STATION_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[ResourceType]) -> None:
        tenant = current_membership(self.request).tenant
        siblings = ResourceType.objects.for_tenant(tenant)
        serializer.save(tenant=tenant, position=next_position(siblings))

    def siblings(self, item: ResourceType) -> QuerySet[ResourceType]:
        return ResourceType.objects.for_tenant(item.tenant)


class StationViewSet(
    TenantScopedViewSetMixin[Resource],
    HistoryViewSetMixin[Resource],
    PartialUpdateMixin[Resource],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Resource],
):
    """Stations of every type. Their type's count adds and archives them; here they are renamed."""

    queryset = Resource.objects.select_related("resource_type")
    serializer_class = StationSerializer
    permission_classes = STATION_PERMISSIONS
