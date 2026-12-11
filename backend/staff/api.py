"""The people who work in the salon (FIN-3, extended by SVC-4).

Every member reads the people, their colours and who performs what (the calendar needs it);
changes need manage_staff.
"""

from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import (
    HistoryViewSetMixin,
    MoveSerializer,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Membership, Perm
from core.permissions import HasPerm
from scheduling.shifts import remove_future_shifts
from services.models import Resource, Service

from . import profile
from .models import StaffMember


class StaffMemberSerializer(TenantScopedModelSerializer[StaffMember]):
    services = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Service.objects.all(),
        required=False,
        help_text="The services the person performs. Saving sends the full list.",
    )
    stations = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Resource.objects.all(),
        required=False,
        help_text="The person's own stations, at most one of each type.",
    )

    class Meta:
        model = StaffMember
        fields = [
            "id",
            "first_name",
            "last_name",
            "is_active",
            "membership",
            "color",
            "takes_bookings",
            "position",
            "services",
            "stations",
        ]
        read_only_fields = ["position"]
        extra_kwargs = {
            "membership": {
                "validators": [],
                "help_text": "The person's account in the app, if they have one.",
            },
            "color": {"required": False, "help_text": "#RRGGBB; new people get the next one."},
        }

    def validate_membership(self, membership: Membership | None) -> Membership | None:
        if membership is None:
            return None
        unchanged = self.instance is not None and self.instance.membership_id == membership.pk
        if not unchanged and not (membership.is_active and membership.user.has_usable_password()):
            raise serializers.ValidationError(
                _("Only active accounts of people who accepted the invitation can be linked.")
            )
        linked = StaffMember.objects.filter(membership=membership)
        if self.instance is not None:
            linked = linked.exclude(pk=self.instance.pk)
        if linked.exists():
            raise serializers.ValidationError(
                _("This account is already linked to another person.")
            )
        return membership

    def validate_color(self, color: str) -> str:
        return color.upper()

    def validate_services(self, services: list[Service]) -> list[Service]:
        linked = {service.pk for service in self.instance.services} if self.instance else set()
        if any(service.is_archived and service.pk not in linked for service in services):
            raise serializers.ValidationError(_("Archived services cannot be assigned."))
        return services

    def validate_stations(self, stations: list[Resource]) -> list[Resource]:
        if any(station.is_archived or station.resource_type.is_archived for station in stations):
            raise serializers.ValidationError(_("Archived stations cannot be assigned."))
        types = [station.resource_type_id for station in stations]
        if len(types) != len(set(types)):
            raise serializers.ValidationError(_("Choose at most one own station of each type."))
        return stations

    def create(self, validated_data: dict[str, Any]) -> StaffMember:
        services = validated_data.pop("services", None)
        stations = validated_data.pop("stations", None)
        tenant = validated_data["tenant"]
        validated_data.setdefault("color", profile.next_color(tenant))
        validated_data["position"] = profile.next_position(tenant)
        with transaction.atomic():
            member = super().create(validated_data)
            self._save_links(member, services, stations)
        return member

    def update(self, instance: StaffMember, validated_data: dict[str, Any]) -> StaffMember:
        services = validated_data.pop("services", None)
        stations = validated_data.pop("stations", None)
        deactivated = instance.is_active and validated_data.get("is_active") is False
        with transaction.atomic():
            member = super().update(instance, validated_data)
            self._save_links(member, services, stations)
            if deactivated:
                remove_future_shifts(member)
        return member

    def _save_links(
        self,
        member: StaffMember,
        services: list[Service] | None,
        stations: list[Resource] | None,
    ) -> None:
        if services is not None:
            profile.set_services(member, services)
        if stations is not None:
            profile.set_stations(member, stations)
        # The response shows the saved lists.
        member._prefetched_objects_cache = {}  # type: ignore[attr-defined]


class StaffMemberViewSet(
    TenantScopedViewSetMixin[StaffMember],
    HistoryViewSetMixin[StaffMember],
    PartialUpdateMixin[StaffMember],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[StaffMember],
):
    """``PATCH`` with ``is_active`` deactivates or reactivates a person."""

    queryset = StaffMember.objects.prefetch_related(
        "service_links__service", "station_links__resource"
    )
    serializer_class = StaffMemberSerializer
    permission_classes = [IsAuthenticated, HasPerm(write=Perm.MANAGE_STAFF)]

    @extend_schema(request=MoveSerializer, responses={204: None})
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Moves the person up or down in the calendar order."""
        member = self.get_object()
        data = MoveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        profile.move(member, data.validated_data["direction"])
        return Response(status=status.HTTP_204_NO_CONTENT)
