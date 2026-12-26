"""Clients, their tags and sources (CLI-1).

Everyone in the salon reads all clients (staff need the alert during a visit); changes need
``manage_clients``, the CSV export ``export_data`` and the source dictionary ``manage_settings``.
"""

import calendar
from collections import defaultdict
from datetime import date
from typing import Any, cast

from django.db import transaction
from django.db.models import QuerySet, TextChoices, prefetch_related_objects
from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.fields import Field
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryUserSerializer,
    HistoryViewSetMixin,
    OrderedViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm, Tenant, User
from core.ordering import next_position
from core.permissions import HasPerm, ReadsClients, current_membership
from core.tenancy import request_tenant
from finance.exports import XLSX_TYPE, file_response
from finance.recurring import tenant_today

from .consents import record_consents
from .data_copy import client_copy, copy_file_name, has_health_data
from .exports import client_csv
from .filters import ClientFilter
from .merge import (
    MERGE_FIELD_CHOICES,
    DuplicateReason,
    Suggestion,
    dismiss,
    duplicate_suggestions,
    merge_clients,
)
from .models import (
    Client,
    ClientConsent,
    ClientSource,
    ClientTag,
)
from .removal import RemovalState, removal_state, remove_client_data, typed_name
from .text import fold, normalise_phone
from .visits import with_visit_dates

CLIENT_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(write=Perm.MANAGE_CLIENTS),
]
MAX_BULK = 1000


class ClientSourceSerializer(TenantScopedModelSerializer[ClientSource]):
    class Meta:
        model = ClientSource
        fields = ["id", "name", "position", "is_archived"]
        read_only_fields = ["position"]

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = ClientSource.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A source with this name already exists."))
        return name


class ClientSourceViewSet(
    TenantScopedViewSetMixin[ClientSource],
    HistoryViewSetMixin[ClientSource],
    PartialUpdateMixin[ClientSource],
    OrderedViewSetMixin[ClientSource],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ClientSource],
):
    """Where clients heard of the salon, in the order people set. Archived, never deleted."""

    queryset = ClientSource.objects.all()
    serializer_class = ClientSourceSerializer
    permission_classes = [IsAuthenticated, HasPerm(write=Perm.MANAGE_SETTINGS)]
    pagination_class = None

    def perform_create(self, serializer: BaseSerializer[ClientSource]) -> None:
        tenant = current_membership(self.request).tenant
        siblings = ClientSource.objects.for_tenant(tenant)
        serializer.save(tenant=tenant, position=next_position(siblings))

    def siblings(self, item: ClientSource) -> QuerySet[ClientSource]:
        return ClientSource.objects.for_tenant(item.tenant)


class ClientTagSerializer(TenantScopedModelSerializer[ClientTag]):
    class Meta:
        model = ClientTag
        fields = ["id", "name", "color", "is_archived"]
        extra_kwargs = {"color": {"required": False, "help_text": "#RRGGBB."}}

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = ClientTag.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A tag with this name already exists."))
        return name

    def validate_color(self, color: str) -> str:
        return color.upper()


class ClientTagViewSet(
    TenantScopedViewSetMixin[ClientTag],
    HistoryViewSetMixin[ClientTag],
    PartialUpdateMixin[ClientTag],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ClientTag],
):
    """Client tags by name. Archived, never deleted; an archived tag stays on its clients."""

    queryset = ClientTag.objects.all()
    serializer_class = ClientTagSerializer
    permission_classes = CLIENT_PERMISSIONS
    pagination_class = None


class ConsentSerializer(TenantScopedModelSerializer[ClientConsent]):
    recorded_at = serializers.DateTimeField(
        read_only=True, allow_null=True, help_text="Empty when the client was never asked."
    )
    recorded_by = HistoryUserSerializer(read_only=True, allow_null=True)

    class Meta:
        model = ClientConsent
        fields = ["channel", "purpose", "granted", "source", "recorded_at", "recorded_by"]
        extra_kwargs = {
            "source": {
                "required": False,
                "allow_blank": True,
                "help_text": "Where the answer was given; `reception` when not sent. Empty when "
                "the client was never asked.",
            },
        }


class ClientRefSerializer(serializers.ModelSerializer[Client]):
    class Meta:
        model = Client
        fields = ["id", "first_name", "last_name"]


class OnlineBlockSerializer(serializers.ModelSerializer[Client]):
    reason = serializers.CharField(source="online_block_reason", max_length=200)
    blocked_at = serializers.DateTimeField(source="online_blocked_at", read_only=True)
    blocked_by = HistoryUserSerializer(source="online_blocked_by", read_only=True, allow_null=True)

    class Meta:
        model = Client
        fields = ["reason", "blocked_at", "blocked_by"]


class ClientSerializer(TenantScopedModelSerializer[Client]):
    consents = ConsentSerializer(
        many=True,
        source="current_consents",
        required=False,
        help_text="Reading: the current answer for each channel and purpose (4 items). "
        "Writing: the answers to record; a row is added only for a new or changed answer.",
    )
    same_phone = serializers.SerializerMethodField(
        help_text="Other active clients with the same phone: a warning, saving is allowed."
    )
    referred_by_client = ClientRefSerializer(source="referred_by", read_only=True, allow_null=True)
    online_block = OnlineBlockSerializer(
        read_only=True,
        allow_null=True,
        help_text="Set when she may not book online; change it with `online-block/`.",
    )
    last_visit_at = serializers.DateTimeField(
        read_only=True,
        allow_null=True,
        help_text="The latest completed visit, or the Beautymanago date when it is later.",
    )
    next_visit_at = serializers.DateTimeField(
        read_only=True, allow_null=True, help_text="The earliest scheduled or confirmed visit."
    )
    visit_count = serializers.IntegerField(
        read_only=True, help_text="Completed visits in Zapisani (the import brings no count)."
    )

    class Meta:
        model = Client
        fields = [
            "id",
            "first_name",
            "last_name",
            "phone",
            "email",
            "extra_contact",
            "gender",
            "birth_day",
            "birth_month",
            "birth_year",
            "address",
            "postal_code",
            "city",
            "alert",
            "notes",
            "referral_source",
            "referred_by",
            "referred_by_client",
            "referred_by_text",
            "service_discount_pct",
            "product_discount_pct",
            "tags",
            "consents",
            "external_id",
            "last_visit_at",
            "next_visit_at",
            "visit_count",
            "legacy_last_visit_at",
            "legacy_last_staff",
            "legacy_last_staff_text",
            "is_archived",
            "merged_into",
            "data_removed_at",
            "online_block",
            "same_phone",
            "created_at",
        ]
        read_only_fields = [
            "external_id",
            "legacy_last_visit_at",
            "legacy_last_staff",
            "legacy_last_staff_text",
            "merged_into",
            "data_removed_at",
            "created_at",
        ]
        extra_kwargs = {
            "phone": {
                "help_text": "Stored as E.164 (+48601234567); spaces and dashes are removed and "
                "9 digits get +48."
            },
            "alert": {
                "max_length": 1000,
                "help_text": "Shown in full on the card, in the visit form and on the calendar.",
            },
            "notes": {"max_length": 5000},
            "referred_by_text": {
                "help_text": "The name from the import when it matches no client."
            },
            "external_id": {"help_text": "The client code in Beautymanago."},
            "merged_into": {"help_text": "The client this duplicate was merged into."},
            "created_at": {"help_text": "For imported clients, the date added in Beautymanago."},
        }

    @extend_schema_field(ClientRefSerializer(many=True))
    def get_same_phone(self, client: Client) -> list[dict[str, Any]]:
        if not client.phone:
            return []
        known: dict[str, list[Client]] | None = self.context.get("same_phone")
        if known is None:
            known = same_phone_clients(client.tenant, [client])
        others = [other for other in known.get(client.phone, []) if other.pk != client.pk]
        return list(ClientRefSerializer(others, many=True).data)

    def validate_phone(self, phone: str) -> str:
        try:
            return normalise_phone(phone)
        except ValueError:
            raise serializers.ValidationError(
                _("Enter 9 digits or a number with the country code, e.g. +48 601 234 567.")
            ) from None

    def validate_email(self, email: str) -> str:
        return email.strip().lower()

    def validate_tags(self, tags: list[ClientTag]) -> list[ClientTag]:
        current = set() if self.instance is None else {tag.pk for tag in self.instance.tags.all()}
        if any(tag.is_archived and tag.pk not in current for tag in tags):
            raise serializers.ValidationError(_("This tag is archived."))
        return tags

    def validate_consents(self, answers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kinds = [(answer["channel"], answer["purpose"]) for answer in answers]
        if len(kinds) != len(set(kinds)):
            raise serializers.ValidationError(_("Each consent can be given once."))
        return answers

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        client = self.instance
        if client is not None and client.data_removed_at:
            raise serializers.ValidationError(_("This client's data was removed."))

        def value(field: str) -> Any:
            return attrs[field] if field in attrs else getattr(client, field, None)

        if not value("phone") and not value("email"):
            raise serializers.ValidationError(
                {"phone": _("Enter a phone number or an e-mail address.")}
            )
        self._validate_birthday(value("birth_day"), value("birth_month"), value("birth_year"))
        source = attrs.get("referral_source")
        if (
            source is not None
            and source.is_archived
            and (client is None or client.referral_source_id != source.pk)
        ):
            raise serializers.ValidationError({"referral_source": _("This source is archived.")})
        referred_by = attrs.get("referred_by")
        if referred_by is not None and client is not None and referred_by.pk == client.pk:
            raise serializers.ValidationError({"referred_by": _("A client cannot refer herself.")})
        if client is not None and client.merged_into_id and attrs.get("is_archived") is False:
            raise serializers.ValidationError(
                {"is_archived": _("This client was merged into another one.")}
            )
        return attrs

    @staticmethod
    def _validate_birthday(day: int | None, month: int | None, year: int | None) -> None:
        if (day is None) != (month is None):
            raise serializers.ValidationError(
                {"birth_day": _("Enter both the day and the month of birth.")}
            )
        if day is None or month is None:
            return
        # 29 February is a valid birthday when the year is not known.
        last_day = calendar.monthrange(year or 2000, month)[1]
        if day > last_day:
            raise serializers.ValidationError({"birth_day": _("This day does not exist.")})

    def create(self, validated_data: dict[str, Any]) -> Client:
        answers = validated_data.pop("current_consents", [])
        with transaction.atomic():
            client = super().create(validated_data)
            record_consents(client, answers, user=self._user())
        return client

    def update(self, instance: Client, validated_data: dict[str, Any]) -> Client:
        answers = validated_data.pop("current_consents", [])
        with transaction.atomic():
            client = super().update(instance, validated_data)
            record_consents(client, answers, user=self._user())
        return client

    def _user(self) -> User:
        return current_membership(self.context["request"]).user


def same_phone_clients(tenant: Tenant, clients: list[Client]) -> dict[str, list[Client]]:
    """Active clients sharing a phone with any of ``clients``, by phone."""
    phones = {client.phone for client in clients if client.phone}
    found: dict[str, list[Client]] = defaultdict(list)
    matches = (
        Client.objects.for_tenant(tenant)
        .filter(phone__in=phones, is_archived=False)
        .only("pk", "first_name", "last_name", "phone")
        .order_by("pk")
    )
    for match in matches:
        found[match.phone].append(match)
    return found


class TenantClientsSerializer(serializers.Serializer[None]):
    """Client fields limited to the request's business."""

    client_fields: tuple[str, ...] = ()

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        tenant = request_tenant(self.context.get("request"))
        for name in self.client_fields:
            relation = fields[name]
            assert isinstance(relation, serializers.PrimaryKeyRelatedField)
            relation.queryset = (
                Client.objects.for_tenant(tenant) if tenant is not None else Client.objects.none()
            )
        return fields


class DuplicatePairSerializer(serializers.Serializer[Suggestion]):
    reason = serializers.ChoiceField(choices=DuplicateReason.choices)
    first = ClientSerializer()
    second = ClientSerializer()


class DismissDuplicateSerializer(TenantClientsSerializer):
    client_fields = ("first", "second")

    first = serializers.PrimaryKeyRelatedField(queryset=Client.objects.none())
    second = serializers.PrimaryKeyRelatedField(queryset=Client.objects.none())

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["first"].pk == attrs["second"].pk:
            raise serializers.ValidationError({"second": _("Choose another client.")})
        return attrs


class MergeSerializer(TenantClientsSerializer):
    client_fields = ("other",)

    other = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.none(), help_text="The client merged into this one and archived."
    )
    take = serializers.ListField(
        child=serializers.ChoiceField(choices=MERGE_FIELD_CHOICES),
        allow_empty=True,
        help_text="Groups of fields whose values come from the other client.",
    )


class RemovalStateSerializer(serializers.Serializer[RemovalState]):
    planned_visits = serializers.IntegerField(help_text="They stop the removal.")
    visits_to_check_out = serializers.IntegerField(help_text="They stop the removal.")
    unused_vouchers = serializers.ListField(
        child=serializers.CharField(),
        help_text="Codes of vouchers she can still use: a warning, they stay valid by the code.",
    )
    active_packages = serializers.ListField(
        child=serializers.CharField(),
        help_text="Names of karnety with treatments left: a warning, nobody will find them by "
        "her name.",
    )
    sealed_forms = serializers.IntegerField(
        help_text="Signed forms still inside the retention time: they stay, sealed."
    )
    sealed_until = serializers.DateField(allow_null=True)
    birth_date_needed = serializers.BooleanField(
        help_text="It stops the removal: she signed as a minor and the card has no birthday."
    )


class RemovalSerializer(serializers.Serializer[None]):
    typed_name = serializers.CharField(
        help_text="The client's last name (the first name when there is no other), to confirm."
    )
    requested_on = serializers.DateField(help_text="The day the client asked for it.")

    def validate_typed_name(self, name: str) -> str:
        if fold(name).split() != fold(typed_name(self.context["client"])).split():
            raise serializers.ValidationError(_("This is not the client's name."))
        return name

    def validate_requested_on(self, day: date) -> date:
        if day > tenant_today(self.context["client"].tenant):
            raise serializers.ValidationError(_("This day is in the future."))
        return day


class ClientPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class ClientBulkAction(TextChoices):
    ADD_TAG = "add_tag"
    REMOVE_TAG = "remove_tag"
    ARCHIVE = "archive"
    RESTORE = "restore"


class ClientBulkSerializer(serializers.Serializer[None]):
    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=MAX_BULK)
    action = serializers.ChoiceField(choices=ClientBulkAction.choices)
    tag = serializers.PrimaryKeyRelatedField(
        queryset=ClientTag.objects.none(),
        required=False,
        help_text="The tag to add or remove, for add_tag and remove_tag.",
    )

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        tenant = request_tenant(self.context.get("request"))
        if tenant is not None:
            tag = fields["tag"]
            assert isinstance(tag, serializers.PrimaryKeyRelatedField)
            tag.queryset = ClientTag.objects.for_tenant(tenant)
        return fields

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        tag = attrs.get("tag")
        if attrs["action"] in (ClientBulkAction.ADD_TAG, ClientBulkAction.REMOVE_TAG):
            if tag is None:
                raise serializers.ValidationError({"tag": _("Choose the tag.")})
            if attrs["action"] == ClientBulkAction.ADD_TAG and tag.is_archived:
                raise serializers.ValidationError({"tag": _("This tag is archived.")})
        return attrs


class ClientViewSet(
    TenantScopedViewSetMixin[Client],
    HistoryViewSetMixin[Client],
    PartialUpdateMixin[Client],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Client],
):
    """Clients by last name. Archived, never deleted; filter with ``is_archived=false``."""

    queryset = Client.objects.select_related("referred_by", "online_blocked_by").prefetch_related(
        "tags", "consents__recorded_by"
    )
    serializer_class = ClientSerializer
    permission_classes = [*CLIENT_PERMISSIONS, ReadsClients]
    pagination_class = ClientPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = ClientFilter

    def get_queryset(self) -> QuerySet[Client]:
        return with_visit_dates(super().get_queryset())

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        assert page is not None
        tenant = current_membership(request).tenant
        context = {**self.get_serializer_context(), "same_phone": same_phone_clients(tenant, page)}
        serializer = self.get_serializer(page, many=True, context=context)
        return self.get_paginated_response(serializer.data)

    @extend_schema(request=ClientBulkSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def bulk(self, request: Request) -> Response:
        """Adds or removes a tag, archives or restores many clients: all of them or none."""
        data = ClientBulkSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        ids = set(data.validated_data["ids"])
        bulk_action = data.validated_data["action"]
        tag: ClientTag | None = data.validated_data.get("tag")
        tenant = current_membership(request).tenant
        with transaction.atomic():
            clients = list(Client.objects.for_tenant(tenant).filter(pk__in=ids).select_for_update())
            if len(clients) != len(ids):
                raise serializers.ValidationError({"ids": [_("Some of the clients do not exist.")]})
            if any(client.data_removed_at for client in clients):
                raise serializers.ValidationError(
                    {"ids": [_("The data of some of the clients was removed.")]}
                )
            if bulk_action == ClientBulkAction.RESTORE and any(c.merged_into_id for c in clients):
                raise serializers.ValidationError(
                    {"ids": [_("Merged clients cannot be restored.")]}
                )
            for client in clients:
                if bulk_action == ClientBulkAction.ADD_TAG:
                    client.tags.add(cast(ClientTag, tag))
                elif bulk_action == ClientBulkAction.REMOVE_TAG:
                    client.tags.remove(cast(ClientTag, tag))
                else:
                    archived = bulk_action == ClientBulkAction.ARCHIVE
                    # Saved one by one, so the history of each client records the change.
                    if client.is_archived != archived:
                        client.is_archived = archived
                        client.save()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses=DuplicatePairSerializer(many=True), filters=False)
    @action(detail=False, methods=["get"], pagination_class=None)
    def duplicates(self, request: Request) -> Response:
        """Pairs of active clients that may be one person: the same phone, or the same name and
        a similar phone. Pairs marked as different people are left out."""
        tenant = current_membership(request).tenant
        suggestions = duplicate_suggestions(tenant)
        clients = [client for item in suggestions for client in (item.first, item.second)]
        prefetch_related_objects(
            clients, "referred_by", "online_blocked_by", "tags", "consents__recorded_by"
        )
        same_phone = same_phone_clients(tenant, clients)
        context = {**self.get_serializer_context(), "same_phone": same_phone}
        return Response(
            [DuplicatePairSerializer(item, context=context).data for item in suggestions]
        )

    @extend_schema(request=DismissDuplicateSerializer, responses={204: None})
    @action(detail=False, methods=["post"], url_path="duplicates/dismiss")
    def dismiss_duplicate(self, request: Request) -> Response:
        """Marks two clients as different people, so they are not suggested again."""
        data = DismissDuplicateSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        dismiss(
            current_membership(request).tenant,
            data.validated_data["first"],
            data.validated_data["second"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=MergeSerializer, responses=ClientSerializer)
    @action(detail=True, methods=["post"])
    def merge(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Merges the other client into this one. The other one is archived with
        ``merged_into``; tags and consents are combined, the chosen values come over."""
        client = self.get_object()
        data = MergeSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        merge_clients(client, data.validated_data["other"], data.validated_data["take"])
        return Response(self.get_serializer(self.get_queryset().get(pk=client.pk)).data)

    @extend_schema(request=OnlineBlockSerializer, responses=ClientSerializer)
    @action(detail=True, methods=["post"], url_path="online-block")
    def online_block(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Blocks online booking for every client with this phone, or changes the reason."""
        with transaction.atomic():
            client = self._locked_client()
            data = OnlineBlockSerializer(data=request.data)
            data.is_valid(raise_exception=True)
            if client.data_removed_at:
                raise serializers.ValidationError(_("This client's data was removed."))
            if client.merged_into_id:
                raise serializers.ValidationError(_("This client was merged into another one."))
            if client.online_blocked_at is None:
                client.online_blocked_at = timezone.now()
                client.online_blocked_by = current_membership(request).user
            client.online_block_reason = data.validated_data["online_block_reason"]
            client.save()
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(request=None, responses={200: ClientSerializer})
    @online_block.mapping.delete
    def online_unblock(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Lets her book online again."""
        with transaction.atomic():
            client = self._locked_client()
            if client.online_blocked_at is not None:
                client.online_blocked_at = client.online_blocked_by = None
                client.online_block_reason = ""
                client.save()
        return Response(self.get_serializer(self.get_object()).data)

    def _locked_client(self) -> Client:
        return Client.objects.select_for_update().get(pk=self.get_object().pk)

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.BINARY}, filters=True)
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticated, HasPerm(Perm.EXPORT_DATA)],
    )
    def export(self, request: Request) -> HttpResponse:
        """The clients that the same filters return, as a CSV file for Excel.

        Without the alert and notes, which may hold health information.
        """
        return client_csv(self.filter_queryset(self.get_queryset()))

    @extend_schema(responses={(200, XLSX_TYPE): OpenApiTypes.BINARY})
    @action(
        detail=True,
        methods=["get"],
        url_path="data-copy",
        permission_classes=[IsAuthenticated, HasPerm(Perm.EXPORT_DATA)],
    )
    def data_copy(self, request: Request, *args: Any, **kwargs: Any) -> HttpResponse:
        """Everything the salon keeps about the client, as an XLSX file for her. With forms or
        treatment records in it, it also needs ``treatment_records``."""
        # Treatments depend on clients, so they are imported here, not at the top.
        from treatments.access import log_access
        from treatments.models import AccessKind

        client = self.get_object()
        if has_health_data(client):
            membership = current_membership(request)
            if not membership.has_perm(Perm.TREATMENT_RECORDS):
                raise PermissionDenied(
                    _("The copy has health data. Ask someone who may open the client's forms.")
                )
            log_access(membership.user, client, AccessKind.COPY)
        return file_response(client_copy(client), name=copy_file_name(client), file_type="xlsx")

    @extend_schema(responses=RemovalStateSerializer)
    @action(
        detail=True,
        methods=["get"],
        url_path="data-removal",
        permission_classes=[IsAuthenticated, HasPerm(Perm.REMOVE_CLIENT_DATA)],
    )
    def data_removal(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """What stops removing the client's data, and what to know before it."""
        return Response(RemovalStateSerializer(removal_state(self.get_object())).data)

    @extend_schema(request=RemovalSerializer, responses=ClientSerializer)
    @data_removal.mapping.post
    def remove_data(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Removes her personal data for good, also from the change history and the records merged
        into her. Visits, sales and payments stay without it."""
        client = self.get_object()
        data = RemovalSerializer(data=request.data, context={"request": request, "client": client})
        data.is_valid(raise_exception=True)
        remove_client_data(
            client,
            requested_on=data.validated_data["requested_on"],
            user=current_membership(request).user,
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=client.pk)).data)

    @extend_schema(responses=ConsentSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], url_path="consent-history", pagination_class=None)
    def consent_history(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Every recorded answer of the client, newest first."""
        client = self.get_object()
        return Response(ConsentSerializer(client.consents.all(), many=True).data)
