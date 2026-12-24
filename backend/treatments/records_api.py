"""Treatment records in the visit (TRT-7), for whoever has ``treatment_records``: of the visits
they see, with other records of the same clients only for reading. No phone and no prices."""

from typing import Any

from django.db.models import Q, QuerySet
from django.http import Http404
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import Booking, BookingItem
from bookings.visits import visible_visits
from core.api import (
    HistoryViewSetMixin,
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import HasPerm, current_membership

from .access import log_access
from .models import AccessKind, FormVersion, SkinReaction, TreatmentRecord
from .records import (
    TEXT_FIELDS,
    ItemRecords,
    RecordConflict,
    create_record,
    product_suggestions,
    update_record,
    visit_records,
)
from .templates_api import FieldBlockSerializer


class RecordValueSerializer(serializers.Serializer[None]):
    id = serializers.CharField()
    # DRF moves declared fields off the class, so this does not replace Field.label.
    label = serializers.CharField()  # type: ignore[assignment]
    unit = serializers.CharField(allow_null=True)
    value = serializers.CharField()
    match = serializers.BooleanField()


class TreatmentRecordSerializer(TenantScopedModelSerializer[TreatmentRecord]):
    values = RecordValueSerializer(many=True, read_only=True)
    service = serializers.CharField(source="item.service.name", read_only=True)
    starts_at = serializers.DateTimeField(source="item.starts_at", read_only=True)
    person = serializers.CharField(source="item.staff_member.__str__", read_only=True)

    class Meta:
        model = TreatmentRecord
        fields = [
            "id",
            "item",
            "service",
            "starts_at",
            "person",
            "form_version",
            "values",
            *TEXT_FIELDS,
            "version",
        ]
        read_only_fields = fields


class RecordTextsSerializer(TenantScopedSerializer[None]):
    values = serializers.DictField(
        child=serializers.CharField(allow_blank=True),
        required=False,
        help_text="By the identifier of the field.",
    )
    products = serializers.CharField(
        max_length=500, allow_blank=True, required=False, help_text="Separated by commas."
    )
    reaction = serializers.ChoiceField(
        choices=SkinReaction.choices, allow_blank=True, required=False
    )
    notes = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    next_time = serializers.CharField(max_length=500, allow_blank=True, required=False)


class RecordCreateSerializer(RecordTextsSerializer):
    item = serializers.PrimaryKeyRelatedField(queryset=BookingItem.objects.all())
    form_version = serializers.PrimaryKeyRelatedField(
        queryset=FormVersion.objects.all(),
        allow_null=True,
        required=False,
        help_text="The version whose fields were filled in.",
    )


class RecordChangeSerializer(RecordTextsSerializer):
    version = serializers.IntegerField(
        help_text="The version the change started from; 409 when the record changed meanwhile."
    )


class ItemRecordsSerializer(serializers.Serializer[ItemRecords]):
    item = serializers.IntegerField(source="item.pk")
    service = serializers.CharField(source="item.service.name")
    person = serializers.CharField(source="item.staff_member.__str__")
    form_version = serializers.IntegerField(source="version.pk", allow_null=True, default=None)
    blocks = serializers.SerializerMethodField()
    record = TreatmentRecordSerializer(allow_null=True)
    last = serializers.IntegerField(
        source="last.pk",
        allow_null=True,
        default=None,
        help_text="The earlier record to start from: of the same service when there is one.",
    )
    earlier = TreatmentRecordSerializer(many=True, help_text="The newest first.")

    @extend_schema_field(FieldBlockSerializer(many=True))
    def get_blocks(self, row: ItemRecords) -> Any:
        return row.version.blocks if row.version else []


class VisitQuerySerializer(TenantScopedSerializer[None]):
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all())


def _split(data: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
    return data.get("values"), {name: data[name].strip() for name in TEXT_FIELDS if name in data}


class TreatmentRecordViewSet(
    TenantScopedViewSetMixin[TreatmentRecord],
    HistoryViewSetMixin[TreatmentRecord],
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[TreatmentRecord],
):
    queryset = TreatmentRecord.objects.select_related(
        "item__service", "item__staff_member", "item__booking__client__tenant"
    )
    serializer_class = TreatmentRecordSerializer
    permission_classes = [IsAuthenticated, HasPerm(Perm.TREATMENT_RECORDS)]
    pagination_class = None

    def _visits(self) -> QuerySet[Booking]:
        membership = current_membership(self.request)
        return visible_visits(membership, Booking.objects.for_tenant(membership.tenant))

    def get_queryset(self) -> QuerySet[TreatmentRecord]:
        visits = self._visits()
        seen = Q(item__booking__in=visits)
        if self.request.method in SAFE_METHODS:
            seen |= Q(item__booking__client__in=visits.values("client"))
        return super().get_queryset().filter(seen)

    def get_object(self) -> TreatmentRecord:
        # Every way to one record goes through here, its history too.
        record = super().get_object()
        user = current_membership(self.request).user
        log_access(user, record.item.booking.client, AccessKind.RECORD, record=record)
        return record

    def _shown(self, record: TreatmentRecord, code: int = status.HTTP_200_OK) -> Response:
        shown = self.get_queryset().get(pk=record.pk)
        return Response(self.get_serializer(shown).data, status=code)

    @extend_schema(
        request=RecordCreateSerializer,
        responses={201: TreatmentRecordSerializer, 409: TreatmentRecordSerializer},
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Saves the record of one service. 409 with the record when there already is one."""
        data = RecordCreateSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        item = data.validated_data["item"]
        if not self._visits().filter(pk=item.booking_id).exists():
            raise Http404
        values, texts = _split(data.validated_data)
        try:
            record = create_record(
                item, data.validated_data.get("form_version"), values or {}, texts
            )
        except RecordConflict as conflict:
            return self._shown(conflict.record, status.HTTP_409_CONFLICT)
        return self._shown(record, status.HTTP_201_CREATED)

    @extend_schema(
        request=RecordChangeSerializer,
        responses={200: TreatmentRecordSerializer, 409: TreatmentRecordSerializer},
    )
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Corrects the record. 409 with the current one when it changed after ``version``."""
        record = self.get_object()
        data = RecordChangeSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values, texts = _split(data.validated_data)
        try:
            record = update_record(record, data.validated_data["version"], values, texts)
        except RecordConflict as conflict:
            return self._shown(conflict.record, status.HTTP_409_CONFLICT)
        return self._shown(record)

    @extend_schema(
        parameters=[VisitQuerySerializer],
        responses=ItemRecordsSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"])
    def visit(self, request: Request) -> Response:
        """Every service of a visit with its fields, its record and the client's earlier ones."""
        query = VisitQuerySerializer(
            data=request.query_params, context=self.get_serializer_context()
        )
        query.is_valid(raise_exception=True)
        booking = self._visits().filter(pk=query.validated_data["booking"].pk).first()
        if booking is None:
            raise Http404
        rows = visit_records(booking)
        if any(row.record or row.earlier for row in rows):
            user = current_membership(request).user
            log_access(user, booking.client, AccessKind.VISIT_RECORDS, booking=booking)
        context = self.get_serializer_context()
        return Response([ItemRecordsSerializer(row, context=context).data for row in rows])

    @extend_schema(responses=serializers.ListSerializer(child=serializers.CharField()))
    @action(detail=False, methods=["get"])
    def products(self, request: Request) -> Response:
        """Products typed before, the most used first."""
        return Response(product_suggestions(current_membership(request).tenant))
