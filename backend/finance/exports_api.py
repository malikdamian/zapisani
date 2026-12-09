"""Query parameters and responses shared by the export endpoints (FIN-7)."""

from datetime import date
from typing import Any

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request

from core.models import Perm
from core.permissions import HasPerm

from .exports import XLSX_TYPE, FileType, Table, file_response, period_name, table_file

EXPORT_PERMISSIONS = [IsAuthenticated, HasPerm(Perm.VIEW_FINANCE, Perm.EXPORT_DATA)]

XLSX_RESPONSE = {(200, XLSX_TYPE): OpenApiTypes.BINARY}
FILE_RESPONSES = XLSX_RESPONSE | {(200, "text/csv"): OpenApiTypes.BINARY}


class ExportQuerySerializer(serializers.Serializer[dict[str, Any]]):
    # Not "format": DRF reads that parameter to choose the response format.
    file_type = serializers.ChoiceField(choices=FileType.choices, default=FileType.XLSX)


class YearQuerySerializer(serializers.Serializer[dict[str, Any]]):
    year = serializers.IntegerField(min_value=2000, max_value=2100)


def _query_date(request: Request, name: str) -> date | None:
    try:
        return date.fromisoformat(request.query_params.get(name, ""))
    except ValueError:
        return None


def list_export(request: Request, table: Table) -> HttpResponse:
    """The filtered list as a file named after the dates it covers."""
    query = ExportQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    file_type = query.validated_data["file_type"]
    after, before = _query_date(request, "date_after"), _query_date(request, "date_before")
    return file_response(
        table_file(table, file_type=file_type),
        name=period_name(table.file_name, after, before),
        file_type=file_type,
    )
