"""Import of the Beautymanago price list (SVC-3): a preview, then the import itself."""

from typing import Any

from django.core.files import File
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.fields import Field
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import Perm
from core.permissions import HasPerm, current_membership
from core.tenancy import request_tenant

from .models import ResourceType, ServiceVatRate
from .price_import import (
    DURATION_STEP,
    MAX_DURATION,
    MAX_IMPORT_ROWS,
    ImportField,
    ImportIssue,
    ImportReport,
    ImportRowStatus,
    analyse,
    apply_import,
    clean,
    key,
    parse_rows,
    read_table,
)

IMPORT_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.MANAGE_SERVICES),
]


class PriceImportUploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField(help_text="The Beautymanago price list: XLSX, CSV or TSV.")


class PriceImportChangeSerializer(serializers.Serializer[None]):
    field = serializers.ChoiceField(choices=ImportField.choices)
    before = serializers.CharField(allow_null=True, help_text="Null when empty.")
    after = serializers.CharField(allow_null=True, help_text="Null when empty.")


class PriceImportRowSerializer(serializers.Serializer[None]):
    number = serializers.IntegerField(help_text="The row number in the file.")
    status = serializers.ChoiceField(choices=ImportRowStatus.choices)
    issues = serializers.ListField(child=serializers.ChoiceField(choices=ImportIssue.choices))
    external_id = serializers.CharField(help_text="The Beautymanago code.")
    category = serializers.CharField()
    name = serializers.CharField()
    duration_minutes = serializers.IntegerField(allow_null=True)
    price = serializers.DecimalField(max_digits=8, decimal_places=2)
    price_max = serializers.DecimalField(max_digits=8, decimal_places=2, allow_null=True)
    vat_rate = serializers.ChoiceField(choices=ServiceVatRate.choices)
    station = serializers.CharField(help_text="The station as written in the file.")
    resource_type = serializers.IntegerField(
        allow_null=True, help_text="The station type it matches, or the service's own."
    )
    description = serializers.CharField()
    dropped_note = serializers.CharField(help_text="Stale promotion text left out of the note.")
    is_online_bookable = serializers.BooleanField()
    service = serializers.IntegerField(allow_null=True, help_text="The service it matches.")
    changes = PriceImportChangeSerializer(
        many=True, help_text="What an update would change in the service."
    )
    duplicate_of = serializers.IntegerField(
        allow_null=True, help_text="The number of the row it repeats."
    )


class PriceImportPreviewSerializer(serializers.Serializer[dict[str, Any]]):
    rows = PriceImportRowSerializer(many=True)


class PriceImportServiceSerializer(serializers.Serializer[None]):
    external_id = serializers.CharField(max_length=50, allow_blank=True)
    category = serializers.CharField(max_length=100)
    name = serializers.CharField(max_length=200)
    duration_minutes = serializers.IntegerField(
        min_value=DURATION_STEP, max_value=MAX_DURATION, allow_null=True
    )
    price = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=0)
    price_max = serializers.DecimalField(max_digits=8, decimal_places=2, allow_null=True)
    vat_rate = serializers.ChoiceField(choices=ServiceVatRate.choices)
    resource_type = serializers.PrimaryKeyRelatedField(
        queryset=ResourceType.objects.none(), allow_null=True
    )
    description = serializers.CharField(allow_blank=True, default="")
    is_online_bookable = serializers.BooleanField(default=False)

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        tenant = request_tenant(self.context.get("request"))
        relation = fields["resource_type"]
        assert isinstance(relation, serializers.PrimaryKeyRelatedField)
        relation.queryset = (
            ResourceType.objects.for_tenant(tenant).filter(is_archived=False)
            if tenant is not None
            else ResourceType.objects.none()
        )
        return fields

    def validate_duration_minutes(self, minutes: int | None) -> int | None:
        if minutes is not None and minutes % DURATION_STEP:
            raise serializers.ValidationError(_("Enter the length in steps of 5 minutes."))
        return minutes

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        price_max = attrs.get("price_max")
        if price_max is not None and price_max <= attrs["price"]:
            raise serializers.ValidationError(
                {"price_max": _("The highest price must be higher than the price.")}
            )
        return attrs | {
            "external_id": clean(attrs["external_id"]),
            "category": clean(attrs["category"]),
            "name": clean(attrs["name"]),
        }


class PriceImportSerializer(serializers.Serializer[None]):
    rows = PriceImportServiceSerializer(many=True)

    def validate_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows or len(rows) > MAX_IMPORT_ROWS:
            raise serializers.ValidationError(_("Choose at least one row to import."))
        names: set[tuple[str, str]] = set()
        codes: set[str] = set()
        for row in rows:
            name = (key(row["category"]), key(row["name"]))
            if name in names:
                raise serializers.ValidationError(
                    _('Two rows add "%(name)s" to the same category. Untick one of them.')
                    % {"name": row["name"]}
                )
            names.add(name)
            if row["external_id"] in codes:
                raise serializers.ValidationError(
                    _('Two rows have the code "%(code)s". Untick one of them.')
                    % {"code": row["external_id"]}
                )
            if row["external_id"]:
                codes.add(row["external_id"])
        return rows


class PriceImportReportSerializer(serializers.Serializer[ImportReport]):
    created = serializers.IntegerField()
    updated = serializers.IntegerField()
    unchanged = serializers.IntegerField()
    categories_created = serializers.IntegerField()


class PriceImportPreviewView(APIView):
    """Reads the file and shows what the import would do. Saves nothing."""

    permission_classes = IMPORT_PERMISSIONS
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": PriceImportUploadSerializer},
        responses=PriceImportPreviewSerializer,
    )
    def post(self, request: Request) -> Response:
        upload = PriceImportUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        file: File[bytes] = upload.validated_data["file"]
        tenant = current_membership(request).tenant
        rows = analyse(tenant, parse_rows(read_table(file)))
        return Response(PriceImportPreviewSerializer({"rows": rows}).data)


class PriceImportView(APIView):
    """Imports the chosen rows in one transaction and reports what changed."""

    permission_classes = IMPORT_PERMISSIONS

    @extend_schema(request=PriceImportSerializer, responses=PriceImportReportSerializer)
    def post(self, request: Request) -> Response:
        data = PriceImportSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        report = apply_import(tenant, data.validated_data["rows"])
        return Response(PriceImportReportSerializer(report).data)
