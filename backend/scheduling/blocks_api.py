"""Calendar blocks and their kinds (BLK-1, DECISIONS.md "Calendar blocks").

Whoever sees the whole calendar reads every block, others their own and the team's. Blocks for
other people or the whole team need ``edit_all_schedules``; with ``edit_own_schedule`` a person
changes blocks for herself only. Kinds are a setting (``manage_settings``).
"""

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import ProtectedError, Q, QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import PartialUpdateMixin, TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Membership, Perm
from core.permissions import HasAnyFlag, HasPerm, current_membership
from core.tenancy import request_tenant
from staff.models import StaffMember

from .blocks import (
    SCOPES,
    RuleError,
    block_kinds,
    change_block,
    delete_block,
    is_occurrence,
    parse_rule,
)
from .models import BlockKind, CalendarBlock
from .shifts import editable_people, own_people, sees_whole_calendar

# Longer absences are time off; a block is at most a day.
MAX_LENGTH = dt.timedelta(days=1)


class BlockKindSerializer(TenantScopedModelSerializer[BlockKind]):
    class Meta:
        model = BlockKind
        fields = ["id", "name", "color", "default_minutes", "position", "is_archived"]

    def validate_color(self, value: str) -> str:
        if len(value) != 7 or not value.startswith("#"):
            raise serializers.ValidationError(_("Choose a colour like #7950F2."))
        try:
            int(value[1:], 16)
        except ValueError as error:
            raise serializers.ValidationError(_("Choose a colour like #7950F2.")) from error
        return value.upper()

    def validate_default_minutes(self, value: int | None) -> int | None:
        if value is not None and (value % 5 or not 0 < value <= 24 * 60):
            raise serializers.ValidationError(_("Enter the length in steps of 5 minutes."))
        return value

    def validate_name(self, value: str) -> str:
        tenant = request_tenant(self.context.get("request"))
        assert tenant is not None
        taken = BlockKind.objects.for_tenant(tenant).filter(name__iexact=value.strip())
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise serializers.ValidationError(_("A kind with this name already exists."))
        return value.strip()


class BlockKindViewSet(
    TenantScopedViewSetMixin[BlockKind],
    PartialUpdateMixin[BlockKind],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[BlockKind],
):
    """Kinds of calendar blocks ("Rodzaje blokad"), archived ones too, in their order."""

    queryset = BlockKind.objects.all()
    serializer_class = BlockKindSerializer
    permission_classes = [IsAuthenticated, HasPerm(write=Perm.MANAGE_SETTINGS)]
    pagination_class = None

    def get_queryset(self) -> QuerySet[BlockKind]:
        tenant = request_tenant(self.request)
        if self.action == "list" and tenant is not None:
            block_kinds(tenant)
        return super().get_queryset()

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deletes a kind no block uses; a used kind is archived instead (PATCH)."""
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError as error:
            raise serializers.ValidationError(
                _("Blocks use this kind. Archive it instead.")
            ) from error


class CalendarBlockSerializer(TenantScopedModelSerializer[CalendarBlock]):
    title = serializers.CharField(
        max_length=100, required=False, allow_blank=True, help_text="Empty: the kind's name."
    )
    rrule = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        help_text="Empty for once, or an RRULE of ADR 010: FREQ=DAILY; FREQ=WEEKLY;BYDAY=MO,TH; "
        "FREQ=MONTHLY;BYMONTHDAY=1 or FREQ=MONTHLY;BYDAY=-1MO; with an optional UNTIL=YYYYMMDD.",
    )

    class Meta:
        model = CalendarBlock
        fields = [
            "id",
            "kind",
            "title",
            "note",
            "starts_at",
            "ends_at",
            "all_day",
            "staff_members",
            "whole_team",
            "rrule",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]
        extra_kwargs = {
            "starts_at": {"help_text": "The first occurrence; for all day any time of the day."},
            "staff_members": {"required": False},
        }

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        people = fields["staff_members"]
        assert isinstance(people, serializers.ManyRelatedField)
        relation = people.child_relation
        assert relation.queryset is not None
        relation.queryset = relation.queryset.filter(is_active=True)
        return fields

    def validate_rrule(self, value: str) -> str:
        if not value.strip():
            return ""
        try:
            return parse_rule(value).text()
        except RuleError as error:
            raise serializers.ValidationError(error.message) from error

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        block = self.instance
        assert block is None or isinstance(block, CalendarBlock)

        def value(name: str) -> Any:
            if name in attrs:
                return attrs[name]
            if block is None:
                return None
            if name == "staff_members":
                return list(block.staff_members.all())
            return getattr(block, name)

        kind: BlockKind = value("kind")
        if kind.is_archived and (block is None or block.kind_id != kind.pk):
            raise serializers.ValidationError({"kind": [_("This kind is archived.")]})
        if "title" in attrs or block is None:
            attrs["title"] = (attrs.get("title") or "").strip() or kind.name
        whole_team, people = bool(value("whole_team")), value("staff_members") or []
        if whole_team and people:
            raise serializers.ValidationError(
                {"staff_members": [_("Leave the people empty for the whole team.")]}
            )
        if not whole_team and not people:
            raise serializers.ValidationError(
                {"staff_members": [_("Choose the people or the whole team.")]}
            )
        start, end = value("starts_at"), value("ends_at")
        if start is None or end is None:
            raise serializers.ValidationError(_("Give the start and the end."))
        if value("all_day"):
            tenant = request_tenant(self.context.get("request"))
            assert tenant is not None
            zone = ZoneInfo(tenant.time_zone)
            day = start.astimezone(zone).date()
            start = dt.datetime.combine(day, dt.time(), zone)
            end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), zone)
            if "starts_at" in attrs or "all_day" in attrs:
                attrs["starts_at"], attrs["ends_at"] = start, end
        if end <= start:
            raise serializers.ValidationError({"ends_at": [_("The end must be after the start.")]})
        if end - start > MAX_LENGTH:
            raise serializers.ValidationError(
                {"ends_at": [_("A block lasts at most a day. Use time off for longer.")]}
            )
        return attrs


SCOPE_PARAMETERS = [
    OpenApiParameter(
        "scope",
        str,
        enum=list(SCOPES),
        description="For a repeating block: only this occurrence, it and the following ones, "
        "or all (the default).",
    ),
    OpenApiParameter(
        "occurrence_start",
        dt.datetime,
        description="The original start of the occurrence, for scope this and following.",
    ),
]


def _check_people(membership: Membership, whole_team: bool, people: list[StaffMember]) -> None:
    allowed = editable_people(membership)
    if allowed is None:
        return
    own = set(allowed.values_list("pk", flat=True))
    if not own:
        raise PermissionDenied(_("You cannot add blocks to the calendar."))
    if whole_team or any(person.pk not in own for person in people):
        raise PermissionDenied(_("You can add blocks only for yourself."))


@extend_schema_view(
    partial_update=extend_schema(parameters=SCOPE_PARAMETERS),
    destroy=extend_schema(parameters=SCOPE_PARAMETERS),
)
class CalendarBlockViewSet(
    TenantScopedViewSetMixin[CalendarBlock],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[CalendarBlock],
):
    """Calendar blocks as stored, with their repeat rules; ``scheduling/calendar/`` gives the
    occurrences of a range."""

    queryset = CalendarBlock.objects.filter(is_archived=False).prefetch_related("staff_members")
    serializer_class = CalendarBlockSerializer
    permission_classes = [IsAuthenticated, HasAnyFlag]
    pagination_class = None

    def get_queryset(self) -> QuerySet[CalendarBlock]:
        blocks = super().get_queryset()
        membership = current_membership(self.request)
        if sees_whole_calendar(membership):
            return blocks
        mine = CalendarBlock.objects.filter(staff_members__in=own_people(membership))
        return blocks.filter(Q(whole_team=True) | Q(pk__in=mine.values("pk")))

    def perform_create(self, serializer: BaseSerializer[CalendarBlock]) -> None:
        membership = current_membership(self.request)
        data = serializer.validated_data
        _check_people(membership, data.get("whole_team", False), data.get("staff_members", []))
        serializer.save(tenant=membership.tenant, created_by=membership.user)

    def _scope(self, block: CalendarBlock) -> tuple[str, dt.datetime | None]:
        params = self.request.query_params
        scope = params.get("scope", "all")
        if scope not in SCOPES:
            raise serializers.ValidationError({"scope": [_("Choose this, following or all.")]})
        if not block.rrule or (scope == "all" and "occurrence_start" not in params):
            return scope, None
        field = serializers.DateTimeField()
        try:
            # For "all" it is optional: new times then move the series by the same change.
            start = field.to_internal_value(params.get("occurrence_start", ""))
        except serializers.ValidationError as error:
            raise serializers.ValidationError(
                {"occurrence_start": [_("Give the start of the occurrence.")]}
            ) from error
        zone = ZoneInfo(block.tenant.time_zone)
        known = block.exceptions.filter(original_start=start).exists()
        if not known and not is_occurrence(block, start, zone):
            raise serializers.ValidationError(
                {"occurrence_start": [_("The block has no occurrence at this time.")]}
            )
        return scope, start

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Changes the block; for a repeating one, ``scope`` says which occurrences. The times
        sent are those of the occurrence. Answers with the block that holds the change (a new
        one for "following", or for "this" when more than the time changes)."""
        block = self.get_object()
        scope, start = self._scope(block)
        serializer = self.get_serializer(block, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        membership = current_membership(request)
        _check_people(membership, block.whole_team, list(block.staff_members.all()))
        data = dict(serializer.validated_data)
        _check_people(
            membership,
            data.get("whole_team", block.whole_team),
            data.get("staff_members", list(block.staff_members.all())),
        )
        result = change_block(block, data, scope, start)
        return Response(self.get_serializer(result).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        block = self.get_object()
        scope, start = self._scope(block)
        _check_people(
            current_membership(request), block.whole_team, list(block.staff_members.all())
        )
        delete_block(block, scope, start)
        return Response(status=status.HTTP_204_NO_CONTENT)
