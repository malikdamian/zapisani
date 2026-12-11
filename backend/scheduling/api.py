"""Opening hours, closed days and the schedule settings (SVC-8).

Every member reads them (the schedule and the calendar follow them); changes need
manage_settings.
"""

import datetime as dt
from typing import Any

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import generics, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import HasPerm, current_membership

from .models import ClosedDay, OpeningHours, ScheduleSettings
from .opening import add_closed_days, opening_hours, polish_holidays, schedule_settings

SETTINGS_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(write=Perm.MANAGE_SETTINGS),
]


class OpeningHoursSerializer(TenantScopedModelSerializer[OpeningHours]):
    class Meta:
        model = OpeningHours
        fields = ["id", "weekday", "opens_at", "closes_at", "is_closed"]
        read_only_fields = ["weekday"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        def value(name: str) -> Any:
            return attrs[name] if name in attrs else getattr(self.instance, name, None)

        if value("is_closed"):
            return attrs
        opens_at, closes_at = value("opens_at"), value("closes_at")
        if opens_at is None or closes_at is None:
            raise serializers.ValidationError({"opens_at": [_("Set the hours of an open day.")]})
        if opens_at >= closes_at:
            raise serializers.ValidationError(
                {"closes_at": [_("The salon must close after it opens.")]}
            )
        return attrs


class OpeningHoursViewSet(
    TenantScopedViewSetMixin[OpeningHours],
    HistoryViewSetMixin[OpeningHours],
    PartialUpdateMixin[OpeningHours],
    mixins.ListModelMixin,
    viewsets.GenericViewSet[OpeningHours],
):
    """The seven weekdays, Monday first. Days are changed, never added or removed."""

    queryset = OpeningHours.objects.all()
    serializer_class = OpeningHoursSerializer
    permission_classes = SETTINGS_PERMISSIONS
    pagination_class = None

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        # A business that has never opened the settings gets the default hours here.
        opening_hours(current_membership(request).tenant)
        return super().list(request, *args, **kwargs)


class ClosedDaySerializer(TenantScopedModelSerializer[ClosedDay]):
    class Meta:
        model = ClosedDay
        fields = ["id", "date", "name", "is_archived"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance
        # A new closed day always sends its date.
        date: dt.date = attrs["date"] if "date" in attrs or instance is None else instance.date
        is_archived = attrs.get("is_archived", getattr(self.instance, "is_archived", False))
        if is_archived:
            return attrs
        tenant = current_membership(self.context["request"]).tenant
        same_date = ClosedDay.objects.for_tenant(tenant).filter(date=date, is_archived=False)
        if self.instance is not None:
            same_date = same_date.exclude(pk=self.instance.pk)
        if same_date.exists():
            raise serializers.ValidationError(
                {"date": [_("This date is already on the closed days list.")]}
            )
        return attrs


class HolidaysSerializer(serializers.Serializer[None]):
    year = serializers.IntegerField(min_value=2000, max_value=2100)


class ClosedDayViewSet(
    TenantScopedViewSetMixin[ClosedDay],
    HistoryViewSetMixin[ClosedDay],
    PartialUpdateMixin[ClosedDay],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ClosedDay],
):
    """Dates the salon is closed, by date. Archived, never deleted."""

    queryset = ClosedDay.objects.all()
    serializer_class = ClosedDaySerializer
    permission_classes = SETTINGS_PERMISSIONS
    pagination_class = None

    @extend_schema(request=HolidaysSerializer, responses={201: ClosedDaySerializer(many=True)})
    @action(detail=False, methods=["post"])
    def holidays(self, request: Request) -> Response:
        """Adds the Polish public holidays of a year that are not on the list yet.

        A holiday that was archived stays archived: the salon decided to open that day.
        """
        data = HolidaysSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        added = add_closed_days(tenant, polish_holidays(data.validated_data["year"]))
        serializer = self.get_serializer(added, many=True)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ScheduleSettingsSerializer(TenantScopedModelSerializer[ScheduleSettings]):
    class Meta:
        model = ScheduleSettings
        fields = ["time_off_requires_approval"]


class ScheduleSettingsView(
    TenantScopedViewSetMixin[ScheduleSettings],
    generics.GenericAPIView[ScheduleSettings],
):
    """The business's schedule settings; there is one set per business."""

    queryset = ScheduleSettings.objects.all()
    serializer_class = ScheduleSettingsSerializer
    permission_classes = SETTINGS_PERMISSIONS

    def get_object(self) -> ScheduleSettings:
        return schedule_settings(current_membership(self.request).tenant)

    def get(self, request: Request) -> Response:
        return Response(self.get_serializer(self.get_object()).data)

    def patch(self, request: Request) -> Response:
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
