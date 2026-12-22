"""The waitlist endpoints (WL-1). Everyone who books visits sees and changes the whole list, as
with the salon's paper notebook; booking keeps its own rules."""

import datetime as dt
from typing import Any

from django.db import models, transaction
from django.db.models import Q, QuerySet
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView

from clients.models import Client
from clients.text import search
from core.api import (
    HistoryViewSetMixin,
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.models import User
from core.permissions import current_membership
from core.tenancy import request_membership
from finance.recurring import tenant_today
from messaging.models import MessageStatus
from services.models import Service
from staff.models import StaffMember

from .api import BookingClientSerializer
from .models import WaitlistContact, WaitlistEntry, WaitlistStatus
from .rules import DURATION_STEP, MAX_DURATION
from .waitlist import DEFAULT_DAYS, close, close_many, lock_waiting, uses_waitlist
from .waitlist_matches import Match, Slot, matches, next_slots

MAX_BULK = 200


class UsesWaitlist(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        return membership is not None and uses_waitlist(membership)


def _user_name(user: User | None) -> str | None:
    return (f"{user.first_name} {user.last_name}".strip() or user.email) if user else None


class WaitlistContactSerializer(TenantScopedModelSerializer[WaitlistContact]):
    created_by_name = serializers.SerializerMethodField()
    message_status = serializers.ChoiceField(
        source="message.status",
        choices=MessageStatus.choices,
        read_only=True,
        allow_null=True,
        help_text="What happened to the message; empty for a call.",
    )

    class Meta:
        model = WaitlistContact
        fields = [
            "id",
            "result",
            "starts_at",
            "staff_member",
            "message",
            "message_status",
            "created_by_name",
            "created_at",
        ]
        read_only_fields = ["message", "created_at"]
        extra_kwargs: dict[str, dict[str, Any]] = {
            "starts_at": {"help_text": "The time she was offered, if any."},
            "staff_member": {"help_text": "With whom she was offered the time."},
        }

    def get_created_by_name(self, contact: WaitlistContact) -> str | None:
        return _user_name(contact.created_by)


class WaitlistEntrySerializer(TenantScopedModelSerializer[WaitlistEntry]):
    client_info = BookingClientSerializer(source="client", read_only=True)
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6),
        required=False,
        help_text="0 is Monday; empty: any day.",
    )
    is_expired = serializers.SerializerMethodField(help_text="Waiting, but her last day passed.")
    last_contact = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = WaitlistEntry
        fields = [
            "id",
            "client",
            "client_info",
            "service",
            "duration_minutes",
            "staff_members",
            "date_from",
            "date_to",
            "weekdays",
            "time_from",
            "time_to",
            "note",
            "status",
            "is_expired",
            "booking",
            "last_contact",
            "created_by_name",
            "created_at",
        ]
        read_only_fields = ["status", "booking", "created_at"]
        extra_kwargs: dict[str, dict[str, Any]] = {
            "duration_minutes": {
                "min_value": DURATION_STEP,
                "max_value": MAX_DURATION,
                "help_text": "Empty: the length of the service.",
            },
            "staff_members": {"required": False, "help_text": "Empty: anyone."},
            "date_from": {"required": False, "help_text": "Today when not sent."},
            "date_to": {"required": False, "help_text": "4 weeks later when not sent."},
        }

    def _today(self) -> dt.date:
        return tenant_today(current_membership(self.context["request"]).tenant)

    def get_is_expired(self, entry: WaitlistEntry) -> bool:
        return entry.status == WaitlistStatus.WAITING and entry.date_to < self._today()

    @extend_schema_field(WaitlistContactSerializer(allow_null=True))
    def get_last_contact(self, entry: WaitlistEntry) -> Any:
        contacts = list(entry.contacts.all())
        return (
            WaitlistContactSerializer(contacts[0], context=self.context).data if contacts else None
        )

    def get_created_by_name(self, entry: WaitlistEntry) -> str | None:
        return _user_name(entry.created_by)

    def validate_duration_minutes(self, minutes: int | None) -> int | None:
        if minutes is not None and minutes % DURATION_STEP:
            raise serializers.ValidationError(_("Enter the length in steps of 5 minutes."))
        return minutes

    def validate_weekdays(self, weekdays: list[int]) -> list[int]:
        return sorted(set(weekdays))

    def validate_service(self, service: Service) -> Service:
        if service.is_archived and (
            self.instance is None or self.instance.service_id != service.pk
        ):
            raise serializers.ValidationError(_("This service is archived."))
        return service

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        entry = self.instance
        if entry is None:
            attrs.setdefault("date_from", self._today())
            attrs.setdefault("date_to", attrs["date_from"] + dt.timedelta(days=DEFAULT_DAYS))

        def value(field: str) -> Any:
            return attrs[field] if field in attrs else getattr(entry, field, None)

        if value("date_to") < value("date_from"):
            raise serializers.ValidationError(
                {"date_to": _("The last day cannot be before the first one.")}
            )
        start, end = value("time_from"), value("time_to")
        if start is not None and end is not None and end <= start:
            raise serializers.ValidationError(
                {"time_to": _("The end hour must be after the start.")}
            )
        return attrs


class WaitlistState(models.TextChoices):
    """Entries still on the list, by their last day."""

    WAITING = "waiting", _("waiting")
    EXPIRED = "expired", _("past the last day")
    ALL = "all", _("all")


class WaitlistQuerySerializer(TenantScopedSerializer[None]):
    state = serializers.ChoiceField(choices=WaitlistState.choices, default=WaitlistState.ALL)
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.all(), required=False)
    staff_member = serializers.PrimaryKeyRelatedField(
        queryset=StaffMember.objects.all(),
        required=False,
        help_text="Entries for this person, and those for anyone.",
    )
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all(), required=False)
    search = serializers.CharField(required=False, help_text="The client's name or phone.")


class FreedTimeSerializer(TenantScopedSerializer[None]):
    staff_member = serializers.PrimaryKeyRelatedField(queryset=StaffMember.objects.all())
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError(
                {"ends_at": _("The end hour must be after the start.")}
            )
        return attrs


class WaitlistMatchSerializer(serializers.Serializer[Match]):
    entry = WaitlistEntrySerializer()
    starts_at = serializers.DateTimeField(help_text="The start that fits her best.")
    ends_at = serializers.DateTimeField()
    declined = serializers.BooleanField(
        help_text="She already declined this start with this person."
    )


class WaitlistSlotSerializer(serializers.Serializer[Slot]):
    staff_member = serializers.IntegerField(source="staff_member.pk")
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()


class WaitlistBulkCloseSerializer(serializers.Serializer[None]):
    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=MAX_BULK)


class WaitlistViewSet(
    TenantScopedViewSetMixin[WaitlistEntry],
    HistoryViewSetMixin[WaitlistEntry],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[WaitlistEntry],
):
    """Clients waiting for a time, the longest waiting first. The list has only those still
    waiting; a booked or closed entry can be read by its id."""

    queryset = WaitlistEntry.objects.select_related("client", "created_by").prefetch_related(
        "staff_members", "contacts__created_by", "contacts__message"
    )
    serializer_class = WaitlistEntrySerializer
    permission_classes = [IsAuthenticated, UsesWaitlist]
    pagination_class = None

    def get_queryset(self) -> QuerySet[WaitlistEntry]:
        entries = super().get_queryset()
        if self.action != "list":
            return entries
        query = WaitlistQuerySerializer(
            data=self.request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        values = query.validated_data
        tenant = current_membership(self.request).tenant
        entries = entries.filter(status=WaitlistStatus.WAITING)
        if values["state"] == WaitlistState.WAITING:
            entries = entries.filter(date_to__gte=tenant_today(tenant))
        elif values["state"] == WaitlistState.EXPIRED:
            entries = entries.filter(date_to__lt=tenant_today(tenant))
        if "service" in values:
            entries = entries.filter(service=values["service"])
        if "staff_member" in values:
            entries = entries.filter(
                Q(staff_members=values["staff_member"]) | Q(staff_members__isnull=True)
            )
        if "client" in values:
            entries = entries.filter(client=values["client"])
        if "search" in values:
            clients = search(Client.objects.for_tenant(tenant), values["search"])
            entries = entries.filter(client__in=clients)
        return entries

    def _fresh(self, entry: WaitlistEntry, code: int = status.HTTP_200_OK) -> Response:
        saved = self.get_queryset().get(pk=entry.pk)
        return Response(self.get_serializer(saved).data, status=code)

    @extend_schema(parameters=[WaitlistQuerySerializer])
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer: BaseSerializer[WaitlistEntry]) -> None:
        membership = current_membership(self.request)
        serializer.save(tenant=membership.tenant, created_by=membership.user)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Changes an entry still on the list, e.g. prolongs it with ``date_to``."""
        found = self.get_object()
        with transaction.atomic():
            entry = lock_waiting(found)
            serializer = self.get_serializer(entry, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
        return self._fresh(entry)

    @extend_schema(
        parameters=[FreedTimeSerializer],
        responses=WaitlistMatchSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"])
    def matches(self, request: Request) -> Response:
        """Who is waiting for a time that has just been freed, the longest waiting first."""
        query = FreedTimeSerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        found = matches(
            self.get_queryset(),
            current_membership(request).tenant,
            query.validated_data["staff_member"],
            query.validated_data["starts_at"],
            query.validated_data["ends_at"],
        )
        context = self.get_serializer_context()
        return Response([WaitlistMatchSerializer(match, context=context).data for match in found])

    @extend_schema(responses=WaitlistSlotSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"])
    def slots(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """ "Sprawdź terminy": her first 5 free starts in 14 days, one per person and day."""
        found = next_slots(self.get_object())
        return Response([WaitlistSlotSerializer(slot).data for slot in found])

    @extend_schema(request=None, responses=WaitlistEntrySerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Takes the client off the list without a visit."""
        entry = self.get_object()
        with transaction.atomic():
            close(entry)
        return self._fresh(entry)

    @extend_schema(request=WaitlistBulkCloseSerializer, responses={204: None})
    @action(detail=False, methods=["post"], url_path="bulk-close")
    def bulk_close(self, request: Request) -> Response:
        """Takes several clients off the list: all of them or none."""
        data = WaitlistBulkCloseSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            close_many(current_membership(request).tenant, data.validated_data["ids"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=WaitlistContactSerializer, responses={201: WaitlistEntrySerializer})
    @action(detail=True, methods=["post"])
    def contacts(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Notes a call and its result; answers with the entry."""
        found = self.get_object()
        data = WaitlistContactSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        membership = current_membership(request)
        with transaction.atomic():
            entry = lock_waiting(found)
            data.save(tenant=membership.tenant, entry=entry, created_by=membership.user)
        return self._fresh(entry, status.HTTP_201_CREATED)
