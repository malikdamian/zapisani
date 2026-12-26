"""Ustawienia > Rezerwacja online (DECISIONS.md "Online booking"): ``manage_settings``."""

from pathlib import PurePath
from typing import Any

from django.conf import settings as django_settings
from django.core.files import File
from django.http import FileResponse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import serializers, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Perm
from core.permissions import HasPerm, current_membership
from finance.attachments import JPEG, PNG, WEBP, detect_file_type

from .models import OnlineBookingSettings
from .offer import Missing, missing_offer, missing_texts, online_settings

MAX_LOGO_SIZE = 2 * 1024 * 1024
MAX_TEXT = 20_000


class OnlineBookingSettingsSerializer(TenantScopedModelSerializer[OnlineBookingSettings]):
    page_url = serializers.SerializerMethodField(help_text="The address clients open.")
    missing = serializers.SerializerMethodField(
        help_text="What to fill in before online booking can be switched on."
    )
    logo_version = serializers.SerializerMethodField(
        help_text="Changes with every new logo; empty when there is none."
    )

    class Meta:
        model = OnlineBookingSettings
        fields = [
            "is_enabled",
            "min_notice_hours",
            "max_days_ahead",
            "cancel_limit_hours",
            "max_open_visits",
            "same_service_days",
            "daily_sms_codes",
            "color",
            "welcome_text",
            "privacy_notice",
            "terms",
            "page_url",
            "missing",
            "logo_version",
        ]
        extra_kwargs = {
            "same_service_days": {"help_text": "0 switches this limit off."},
            "color": {"help_text": "#RRGGBB."},
            "privacy_notice": {"max_length": MAX_TEXT},
            "terms": {"max_length": MAX_TEXT},
        }

    def get_page_url(self, settings: OnlineBookingSettings) -> str:
        return f"{django_settings.BOOKING_PAGE_URL}/{settings.tenant.slug}"

    @extend_schema_field(serializers.ListField(child=serializers.ChoiceField(Missing.choices)))
    def get_missing(self, settings: OnlineBookingSettings) -> list[str]:
        texts = missing_texts(settings.terms, settings.privacy_notice)
        return [str(item) for item in (*texts, *missing_offer(settings.tenant))]

    def get_logo_version(self, settings: OnlineBookingSettings) -> str:
        return PurePath(settings.logo.name or "").stem

    def validate_color(self, color: str) -> str:
        return color.upper()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        settings = self.instance
        assert settings is not None
        if not attrs.get("is_enabled", settings.is_enabled):
            return attrs
        texts = missing_texts(
            attrs.get("terms", settings.terms),
            attrs.get("privacy_notice", settings.privacy_notice),
        )
        if settings.is_enabled:
            # The offer may run out while the page is open: other settings can still be saved.
            if texts:
                message = _("Online booking is on, so this text cannot be empty.")
                raise serializers.ValidationError({str(item): message for item in texts})
        elif missing := [*texts, *missing_offer(settings.tenant)]:
            raise serializers.ValidationError({"is_enabled": [item.label for item in missing]})
        return attrs


class LogoSerializer(serializers.Serializer[None]):
    file = serializers.FileField()

    def validate_file(self, file: File[bytes]) -> File[bytes]:
        if (file.size or 0) > MAX_LOGO_SIZE:
            raise serializers.ValidationError(_("The file is larger than 2 MB."))
        return file

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        file_type = detect_file_type(attrs["file"])
        if file_type not in (JPEG, PNG, WEBP):
            raise serializers.ValidationError({"file": _("Add a JPEG, PNG or WebP file.")})
        return attrs | {"content_type": file_type.content_type}


class OnlineBookingSettingsViewSet(
    TenantScopedViewSetMixin[OnlineBookingSettings], viewsets.GenericViewSet[OnlineBookingSettings]
):
    """``online/settings/`` without an id, one per business."""

    queryset = OnlineBookingSettings.objects.all()
    serializer_class = OnlineBookingSettingsSerializer
    permission_classes = [
        IsAuthenticated,
        HasPerm(Perm.MANAGE_SETTINGS),
    ]

    def get_object(self) -> OnlineBookingSettings:
        return online_settings(current_membership(self.request).tenant)

    @extend_schema(
        operation_id="online_settings_retrieve", responses=OnlineBookingSettingsSerializer
    )
    def show(self, request: Request) -> Response:
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(
        operation_id="online_settings_partial_update",
        request=OnlineBookingSettingsSerializer,
        responses=OnlineBookingSettingsSerializer,
    )
    def change(self, request: Request) -> Response:
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(
        operation_id="online_settings_logo_retrieve",
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    def logo(self, request: Request) -> FileResponse:
        settings = self.get_object()
        if not settings.logo:
            raise NotFound()
        response = FileResponse(settings.logo.open("rb"), content_type=settings.logo_type)
        response["Cache-Control"] = "private, max-age=3600"
        return response

    @extend_schema(
        operation_id="online_settings_logo_create",
        request={"multipart/form-data": LogoSerializer},
        responses=OnlineBookingSettingsSerializer,
    )
    def upload_logo(self, request: Request) -> Response:
        upload = LogoSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        settings = self.get_object()
        settings.logo_type = upload.validated_data["content_type"]
        settings.logo = upload.validated_data["file"]
        settings.save()
        return Response(self.get_serializer(settings).data)

    @extend_schema(
        operation_id="online_settings_logo_destroy",
        request=None,
        responses={200: OnlineBookingSettingsSerializer},
    )
    def remove_logo(self, request: Request) -> Response:
        """The page goes back to the salon's name without a logo."""
        settings = self.get_object()
        settings.logo, settings.logo_type = "", ""
        settings.save()
        return Response(self.get_serializer(settings).data)
