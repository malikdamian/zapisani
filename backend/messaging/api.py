"""SMS i e-mail > Szablony and Ustawienia (DECISIONS.md "SMS / e-mail"): ``manage_messaging``."""

import logging
from collections.abc import Collection
from smtplib import SMTPException
from typing import Any

from django.conf import settings as django_settings
from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.text import normalise_phone
from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm, Tenant
from core.permissions import HasPerm, current_membership
from online.links import is_page_open

from .campaigns import campaign_text
from .confirmations import VISIT_LINK, with_visit_link
from .models import (
    TEMPLATE_KIND_CHOICES,
    Channel,
    MessageKind,
    MessageTemplate,
    MessagingSettings,
)
from .providers import Sms, SmsError, email_sender, get_sms_provider, send_email
from .rendering import (
    LINK_VARIABLES,
    RETURN_VARIABLES,
    VARIABLES,
    email_body,
    empty_variables,
    empty_variables_text,
    longest_values,
    render,
    sample_values,
    unknown_variables,
)
from .sms_text import SmsCount, count_sms, sms_text
from .templates import create_default_templates, messaging_settings

MESSAGING_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.MANAGE_MESSAGING),
]


def check_variables(*texts: str, allowed: Collection[str] = VARIABLES) -> None:
    unknown = unknown_variables(*texts, allowed=allowed)
    if unknown:
        names = ", ".join(f"{{{name}}}" for name in unknown)
        raise serializers.ValidationError(
            _("Unknown variables: %(names)s. Use: %(variables)s.")
            % {"names": names, "variables": ", ".join(f"{{{name}}}" for name in allowed)}
        )


def variables_of(kind: str) -> Collection[str]:
    if kind in (MessageKind.CONFIRMATION, MessageKind.REMINDER):
        return LINK_VARIABLES
    return RETURN_VARIABLES if kind == MessageKind.RETURN_VISIT else VARIABLES


def full_text(tenant: Tenant, kind: str, channel: str, text: str) -> str:
    """A template's text as it goes, with the line that the app adds: about resigning, or the link
    in the confirmation of a visit booked online."""
    if kind == MessageKind.RETURN_VISIT:
        return campaign_text(text)
    if kind == MessageKind.CONFIRMATION and channel == Channel.SMS and is_page_open(tenant):
        return with_visit_link(text)
    return text


class MessagingSettingsSerializer(TenantScopedModelSerializer[MessagingSettings]):
    email_sender = serializers.SerializerMethodField(
        help_text="The From of e-mails: the sender name (or the salon's) on the server's address."
    )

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
            "campaign_min_days",
            "return_lead_days",
            "return_enabled",
            "return_send_time",
            "care_channel",
            "care_send_time",
            "quiet_hours_start",
            "quiet_hours_end",
            "strip_diacritics",
            "sms_sender",
            "sms_part_price",
            "salon_phone",
            "salon_address",
            "review_link",
            "email_sender_name",
            "email_reply_to",
            "email_sender",
        ]

    def get_email_sender(self, settings: MessagingSettings) -> str:
        return email_sender(settings)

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
            check_variables(subject, text, allowed=variables_of(template.kind if template else ""))
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"text": error.detail}) from None
        if template and VISIT_LINK in f"{subject} {text}" and not is_page_open(template.tenant):
            raise serializers.ValidationError(
                {"text": _("The link to the visit works only while online booking is on.")}
            )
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
    kind = serializers.ChoiceField(
        choices=TEMPLATE_KIND_CHOICES,
        required=False,
        allow_blank=True,
        default="",
        help_text="The template's kind: return_visit has fewer variables and a fixed last line.",
    )
    channel = serializers.ChoiceField(choices=Channel.choices)
    subject = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(allow_blank=True, trim_whitespace=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            check_variables(attrs["subject"], attrs["text"], allowed=variables_of(attrs["kind"]))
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
        return {"subject": render(subject, values), "text": email_body(text, values), "sms": None}
    sent = sms_text(body, settings.strip_diacritics)
    return {"subject": "", "text": sent, "sms": sms_count_data(count_sms(sent), settings)}


def sms_count_data(count: SmsCount, settings: MessagingSettings) -> dict[str, Any]:
    """For ``SmsCountSerializer``: the count with its estimated cost."""
    return {
        "characters": count.characters,
        "parts": count.parts,
        "unicode_characters": list(count.unicode_characters),
        "cost": count.parts * settings.sms_part_price,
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
        kind = given["kind"]
        texts = (
            given["channel"],
            given["subject"],
            full_text(tenant, kind, given["channel"], given["text"]),
        )
        # An invitation is about one service.
        services = 1 if kind == MessageKind.RETURN_VISIT else 2
        preview = {
            "sample": rendered(settings, *texts, sample_values(tenant, settings)),
            "longest": rendered(settings, *texts, longest_values(tenant, settings, services)),
        }
        return Response(PreviewSerializer(preview).data)


SMS_MODES = [("smsapi", "SMSAPI"), ("test", "Test")]


class SmsStatusSerializer(serializers.Serializer[dict[str, Any]]):
    mode = serializers.ChoiceField(
        choices=SMS_MODES,
        help_text="test: messages are only logged (console provider).",
    )
    connected = serializers.BooleanField()
    balance = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True, help_text="SMSAPI points (PLN)."
    )
    sender = serializers.CharField(allow_blank=True)
    sender_status = serializers.ChoiceField(
        choices=[
            ("", "No name"),
            ("active", "Active"),
            ("pending", "Pending"),
            ("missing", "Missing"),
        ],
        allow_blank=True,
    )
    error = serializers.CharField(allow_blank=True)


class EmailStatusSerializer(serializers.Serializer[dict[str, Any]]):
    mode = serializers.ChoiceField(choices=[("smtp", "SMTP"), ("test", "Test")])
    sender = serializers.CharField()
    reply_to = serializers.CharField(allow_blank=True)


class ConnectionStatusSerializer(serializers.Serializer[dict[str, Any]]):
    sms = SmsStatusSerializer()
    email = EmailStatusSerializer()


class MessagingStatusView(APIView):
    """SMS i e-mail > Ustawienia > Połączenia: whether SMSAPI and e-mail are set up."""

    permission_classes = MESSAGING_PERMISSIONS

    @extend_schema(responses=ConnectionStatusSerializer)
    def get(self, request: Request) -> Response:
        settings = messaging_settings(current_membership(request).tenant)
        account = get_sms_provider().account(settings.sms_sender)
        email_backend = str(django_settings.MAILERS["default"]["BACKEND"])
        status = {
            "sms": {
                "mode": "smsapi" if django_settings.SMS_PROVIDER == "smsapi" else "test",
                "connected": account.connected,
                "balance": account.balance,
                "sender": settings.sms_sender,
                "sender_status": account.sender_status,
                "error": account.error,
            },
            "email": {
                "mode": "smtp" if email_backend.endswith("smtp.EmailBackend") else "test",
                "sender": email_sender(settings),
                "reply_to": settings.email_reply_to,
            },
        }
        return Response(ConnectionStatusSerializer(status).data)


# Used when the test comes from Ustawienia, without a template.
TEST_TEXT = "Wiadomość próbna z Zapisani. {salon}"


def checked_phone(value: str) -> str:
    """The number a test SMS goes to, or a validation error."""
    try:
        phone = normalise_phone(value)
    except ValueError:
        phone = ""
    if not phone:
        raise serializers.ValidationError({"phone": _("Enter a phone number.")})
    return phone


class TestMessageInputSerializer(serializers.Serializer[None]):
    kind = serializers.ChoiceField(
        choices=TEMPLATE_KIND_CHOICES, required=False, allow_blank=True, default=""
    )
    channel = serializers.ChoiceField(choices=Channel.choices)
    subject = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(
        required=False, allow_blank=True, default="", help_text="For an SMS: where it goes."
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            check_variables(attrs["subject"], attrs["text"], allowed=variables_of(attrs["kind"]))
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"text": error.detail}) from None
        if attrs["channel"] == Channel.SMS:
            attrs["phone"] = checked_phone(attrs["phone"])
        return attrs


logger = logging.getLogger(__name__)


def sms_failed(code: int | None) -> str:
    """What the person sees when a test SMS fails. The provider's own text stays in the log:
    it can name internals and is in English."""
    if code is None:
        return _("SMSAPI did not send the SMS. Try again later.")
    return _(
        "SMSAPI did not send the SMS (error %(code)d). Check the number, the sender name and the "
        "balance."
    ) % {"code": int(code)}


class TestMessageSerializer(serializers.Serializer[dict[str, Any]]):
    to = serializers.CharField()
    text = serializers.CharField()


def send_test_sms(phone: str, text: str, settings: MessagingSettings) -> str:
    """Sends a filled-in text to the person who tries it and returns it as it went. It is not
    logged: it is about no client."""
    sms = Sms(to=phone, text=sms_text(text, settings.strip_diacritics), sender=settings.sms_sender)
    try:
        get_sms_provider().send(sms)
    except SmsError as error:
        logger.warning("A test SMS failed: %s", error)
        raise serializers.ValidationError({"detail": sms_failed(error.code)}) from None
    return sms.text


class MessagingTestView(APIView):
    """Sends a test message with the sample visit, now: an SMS to the given number, an e-mail to
    the person's own address. It is not logged: it is about no client."""

    permission_classes = MESSAGING_PERMISSIONS

    @extend_schema(request=TestMessageInputSerializer, responses=TestMessageSerializer)
    def post(self, request: Request) -> Response:
        data = TestMessageInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        given = data.validated_data
        membership = current_membership(request)
        tenant = membership.tenant
        settings = messaging_settings(tenant)
        values = sample_values(tenant, settings)
        text = full_text(tenant, given["kind"], given["channel"], given["text"] or TEST_TEXT)
        if empty := empty_variables(values, given["subject"], text):
            raise serializers.ValidationError({"text": [empty_variables_text(empty)]})
        if given["channel"] == Channel.SMS:
            text = send_test_sms(given["phone"], render(text, values), settings)
            sent = {"to": given["phone"], "text": text}
        else:
            subject = render(given["subject"], values) or _("Test message")
            body = email_body(text, values)
            try:
                send_email(membership.user.email, subject, body, settings)
            except (OSError, SMTPException) as error:
                logger.warning("A test e-mail failed: %s", error)
                raise serializers.ValidationError(
                    {
                        "detail": _(
                            "The e-mail was not sent. Check the e-mail settings of the server."
                        )
                    }
                ) from None
            sent = {"to": membership.user.email, "text": body}
        return Response(TestMessageSerializer(sent).data)
