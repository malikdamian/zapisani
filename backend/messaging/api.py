"""SMS i e-mail > Szablony and Ustawienia (DECISIONS.md "SMS / e-mail"): ``manage_messaging``."""

from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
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

from .models import Channel, MessageTemplate, MessagingSettings
from .rendering import VARIABLES, longest_values, render, sample_values, unknown_variables
from .sms_text import count_sms, sms_text
from .templates import create_default_templates, messaging_settings

MESSAGING_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.MANAGE_MESSAGING),
]


def check_variables(*texts: str) -> None:
    unknown = unknown_variables(*texts)
    if unknown:
        names = ", ".join(f"{{{name}}}" for name in unknown)
        raise serializers.ValidationError(
            _("Unknown variables: %(names)s. Use: %(variables)s.")
            % {"names": names, "variables": ", ".join(f"{{{name}}}" for name in VARIABLES)}
        )


class MessagingSettingsSerializer(TenantScopedModelSerializer[MessagingSettings]):
    class Meta:
        model = MessagingSettings
        fields = [
            "reminders_enabled",
            "reminder_timing",
            "reminder_channel",
            "after_visit_mode",
            "after_visit_hours",
            "after_visit_min_days",
            "after_visit_channel",
            "moved_channel",
            "cancelled_channel",
            "automatic_confirmations",
            "quiet_hours_start",
            "quiet_hours_end",
            "strip_diacritics",
            "sms_sender",
            "sms_part_price",
            "salon_phone",
            "salon_address",
            "review_link",
        ]

    def validate_sms_sender(self, value: str) -> str:
        # SMSAPI accepts registered names of letters, digits and a few signs, at most 11.
        allowed = (char.isascii() and (char.isalnum() or char in " .-") for char in value)
        if not all(allowed):
            raise serializers.ValidationError(
                _("Use only letters without Polish characters, digits, spaces, dots and dashes.")
            )
        return value


class MessagingSettingsViewSet(
    TenantScopedViewSetMixin[MessagingSettings], viewsets.GenericViewSet[MessagingSettings]
):
    """The salon's message settings; ``messaging/settings/`` without an id, one per business."""

    queryset = MessagingSettings.objects.all()
    serializer_class = MessagingSettingsSerializer
    permission_classes = MESSAGING_PERMISSIONS

    def get_object(self) -> MessagingSettings:
        return messaging_settings(current_membership(self.request).tenant)

    @extend_schema(
        operation_id="messaging_settings_retrieve", responses=MessagingSettingsSerializer
    )
    def show(self, request: Request) -> Response:
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(
        operation_id="messaging_settings_partial_update",
        request=MessagingSettingsSerializer,
        responses=MessagingSettingsSerializer,
    )
    def change(self, request: Request) -> Response:
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class MessageTemplateSerializer(TenantScopedModelSerializer[MessageTemplate]):
    class Meta:
        model = MessageTemplate
        fields = ["id", "kind", "channel", "is_enabled", "subject", "text"]
        read_only_fields = ["kind", "channel"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        template = self.instance
        text = attrs.get("text", template.text if template else "")
        subject = attrs.get("subject", template.subject if template else "")
        if not text.strip():
            raise serializers.ValidationError({"text": _("A template cannot be empty.")})
        try:
            check_variables(subject, text)
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"text": error.detail}) from None
        return attrs


class SmsCountSerializer(serializers.Serializer[dict[str, Any]]):
    characters = serializers.IntegerField()
    parts = serializers.IntegerField()
    unicode_characters = serializers.ListField(
        child=serializers.CharField(),
        help_text="Characters outside GSM-7 that make every part 70 / 67 characters long.",
    )
    cost = serializers.DecimalField(max_digits=10, decimal_places=2)


class RenderedSerializer(serializers.Serializer[dict[str, Any]]):
    subject = serializers.CharField()
    text = serializers.CharField(help_text="As it is sent: an SMS without Polish letters if set.")
    sms = SmsCountSerializer(allow_null=True, help_text="Empty for an e-mail.")


class PreviewInputSerializer(serializers.Serializer[None]):
    channel = serializers.ChoiceField(choices=Channel.choices)
    subject = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(allow_blank=True, trim_whitespace=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            check_variables(attrs["subject"], attrs["text"])
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"text": error.detail}) from None
        return attrs


class PreviewSerializer(serializers.Serializer[dict[str, Any]]):
    sample = RenderedSerializer(help_text="The text for a sample visit.")
    longest = RenderedSerializer(
        help_text="The longest text in this salon: its longest names and services."
    )


def rendered(
    settings: MessagingSettings, channel: str, subject: str, text: str, values: dict[str, str]
) -> dict[str, Any]:
    body = render(text, values)
    if channel != Channel.SMS:
        return {"subject": render(subject, values), "text": body, "sms": None}
    sent = sms_text(body, settings.strip_diacritics)
    count = count_sms(sent)
    return {
        "subject": "",
        "text": sent,
        "sms": {
            "characters": count.characters,
            "parts": count.parts,
            "unicode_characters": list(count.unicode_characters),
            "cost": count.parts * settings.sms_part_price,
        },
    }


class MessageTemplateViewSet(
    TenantScopedViewSetMixin[MessageTemplate],
    HistoryViewSetMixin[MessageTemplate],
    PartialUpdateMixin[MessageTemplate],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[MessageTemplate],
):
    """One template per kind and channel; they come with the business, so none are added."""

    queryset = MessageTemplate.objects.all()
    serializer_class = MessageTemplateSerializer
    permission_classes = MESSAGING_PERMISSIONS
    pagination_class = None

    def get_queryset(self) -> QuerySet[MessageTemplate]:
        if self.action == "list":
            create_default_templates(current_membership(self.request).tenant)
        return super().get_queryset()

    @extend_schema(request=PreviewInputSerializer, responses=PreviewSerializer, filters=False)
    @action(detail=False, methods=["post"])
    def preview(self, request: Request) -> Response:
        """A text as it is sent, with its length and cost: for a sample visit and the longest
        case of this salon. The texts need not be saved."""
        data = PreviewInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        settings = messaging_settings(tenant)
        given = data.validated_data
        texts = given["channel"], given["subject"], given["text"]
        preview = {
            "sample": rendered(settings, *texts, sample_values(tenant, settings)),
            "longest": rendered(settings, *texts, longest_values(tenant, settings)),
        }
        return Response(PreviewSerializer(preview).data)
