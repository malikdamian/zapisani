"""Import of the Beautymanago client export (CLI-4): a preview, the import and the CSV of next
visits. Each request sends the file again, so nothing is kept between them."""

from typing import Any
from zoneinfo import ZoneInfo

from django.core.files import File
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from django.utils.translation import pgettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import Perm
from core.permissions import HasPerm, current_membership
from finance.exports import CSV_TYPE
from services.price_import import read_table

from .bm_import import (
    MAX_CLIENT_ROWS,
    ClientImportIssue,
    ClientImportKind,
    ClientImportPreview,
    ClientImportReport,
    analyse,
    apply_import,
    next_visits_csv,
    parse_rows,
)

IMPORT_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.MANAGE_SETTINGS),
]


class ClientImportUploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField(help_text="The Beautymanago client export: XLSX, CSV or TSV.")


class ClientImportIssueSerializer(serializers.Serializer[None]):
    code = serializers.ChoiceField(choices=ClientImportIssue.choices)
    row = serializers.IntegerField(
        allow_null=True, help_text="The earlier row with the same phone, for same_phone."
    )
    name = serializers.CharField(
        help_text="The client with the same phone, or the referrer's name."
    )


class ClientImportRowSerializer(serializers.Serializer[None]):
    number = serializers.IntegerField(help_text="The row number in the file.")
    kind = serializers.ChoiceField(choices=ClientImportKind.choices)
    issues = ClientImportIssueSerializer(many=True)
    source_name = serializers.CharField(help_text="The name as written in the file.")
    source_phone = serializers.CharField(help_text="The phone as written in the file.")
    external_id = serializers.CharField(help_text="The Beautymanago code.")
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    phone = serializers.CharField()
    email = serializers.CharField()
    tags = serializers.ListField(child=serializers.CharField())
    consents = serializers.DictField(
        child=serializers.BooleanField(),
        help_text="The consent columns of the file, e.g. consent_sms_marketing: true.",
    )
    client = serializers.IntegerField(allow_null=True, help_text="The client it updates.")
    changed_fields = serializers.ListField(
        child=serializers.CharField(), help_text="What the import changes in that client."
    )


class ClientImportCountsSerializer(serializers.Serializer[None]):
    new = serializers.IntegerField()
    # DRF moves declared fields off the class, so this does not replace update().
    update = serializers.IntegerField()  # type: ignore[assignment]
    same_phone = serializers.IntegerField()
    check = serializers.IntegerField()
    skipped = serializers.IntegerField()


class ClientImportPreviewSerializer(serializers.Serializer[ClientImportPreview]):
    rows = ClientImportRowSerializer(many=True)
    counts = ClientImportCountsSerializer()
    same_phone_rows = serializers.IntegerField(
        help_text="Rows whose phone another client has: merge suggestions after the import."
    )
    next_visits = serializers.IntegerField(help_text="Rows with a next visit in Beautymanago.")


class ClientImportReportSerializer(serializers.Serializer[ClientImportReport]):
    created = serializers.IntegerField()
    updated = serializers.IntegerField()
    unchanged = serializers.IntegerField()
    skipped = serializers.IntegerField()
    tags_created = serializers.IntegerField()
    sources_created = serializers.IntegerField()


def _preview(request: Request) -> ClientImportPreview:
    upload = ClientImportUploadSerializer(data=request.data)
    upload.is_valid(raise_exception=True)
    file: File[bytes] = upload.validated_data["file"]
    tenant = current_membership(request).tenant
    return analyse(tenant, parse_rows(read_table(file, max_rows=MAX_CLIENT_ROWS)))


class ClientImportPreviewView(APIView):
    """Reads the file and shows what the import would do. Saves nothing."""

    permission_classes = IMPORT_PERMISSIONS
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ClientImportUploadSerializer},
        responses=ClientImportPreviewSerializer,
    )
    def post(self, request: Request) -> Response:
        return Response(ClientImportPreviewSerializer(_preview(request)).data)


class ClientImportView(APIView):
    """Imports the file in one transaction; a second import of the same file changes nothing."""

    permission_classes = IMPORT_PERMISSIONS
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ClientImportUploadSerializer},
        responses=ClientImportReportSerializer,
    )
    def post(self, request: Request) -> Response:
        preview = _preview(request)
        membership = current_membership(request)
        report = apply_import(membership.tenant, preview, membership.user)
        return Response(ClientImportReportSerializer(report).data)


class ClientImportNextVisitsView(APIView):
    """The clients with a next visit in Beautymanago, as a CSV for the switch-over."""

    permission_classes = IMPORT_PERMISSIONS
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ClientImportUploadSerializer},
        responses={(200, "text/csv"): OpenApiTypes.BINARY},
    )
    def post(self, request: Request, *args: Any, **kwargs: Any) -> HttpResponse:
        preview = _preview(request)
        zone = ZoneInfo(current_membership(request).tenant.time_zone)
        response = HttpResponse(next_visits_csv(preview, zone), content_type=CSV_TYPE)
        name = pgettext("file name", "next visits")
        response["Content-Disposition"] = content_disposition_header(
            as_attachment=True, filename=f"{name}.csv"
        )
        return response
