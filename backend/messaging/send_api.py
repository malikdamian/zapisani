"""Manual messages ("Wyślij SMS" / "Wyślij e-mail") and a client's messages for her card."""

from typing import Any

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import Booking, BookingStatus
from clients.models import Client
from core.api import TenantScopedSerializer
from core.permissions import current_membership

from .api import SmsCountSerializer, check_variables, sms_count_data
from .manual import Draft, check_may_send, preview, send, template_text
from .models import TEMPLATE_KIND_CHOICES, Channel, Message
from .recipients import has_notification_consent
from .templates import messaging_settings
from .visits_api import VisitMessageSerializer


class DraftSerializer(TenantScopedSerializer[None]):
    booking = serializers.PrimaryKeyRelatedField(
        queryset=Booking.objects.exclude(status=BookingStatus.DELETED),
        required=False,
        allow_null=True,
        help_text="The visit the message is about; its client gets it.",
    )
    client = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(),
        required=False,
        allow_null=True,
        help_text="Without a visit: who gets it.",
    )
    channel = serializers.ChoiceField(choices=Channel.choices)
    subject = serializers.CharField(required=False, allow_blank=True, default="", max_length=200)
    text = serializers.CharField(required=False, allow_blank=True, default="")
    ignore_consent = serializers.BooleanField(
        required=False,
        default=False,
        help_text="Send without the client's consent (manage_messaging, after a confirmation).",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        booking = attrs.get("booking")
        if booking is not None:
            attrs["client"] = booking.client
        elif attrs.get("client") is None:
            raise serializers.ValidationError({"client": [_("Choose the client or the visit.")]})
        try:
            check_variables(attrs["subject"], attrs["text"])
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"text": error.detail}) from None
        return attrs


class SendPreviewInputSerializer(DraftSerializer):
    template = serializers.ChoiceField(
        choices=TEMPLATE_KIND_CHOICES,
        required=False,
        allow_blank=True,
        default="",
        help_text="Start from this template: its text, filled in, replaces ``text``.",
    )


class SendPreviewSerializer(serializers.Serializer[Any]):
    subject = serializers.CharField(help_text="For the editor: the template's, or as sent.")
    text = serializers.CharField(help_text="For the editor: the template's, or as sent.")
    sent_text = serializers.CharField(help_text="What goes out: Polish letters replaced in SMS.")
    sms = SmsCountSerializer(allow_null=True)
    to = serializers.CharField(help_text="The phone or e-mail; empty when there is none.")
    problem = serializers.CharField(help_text="Why it cannot go as it is; empty when it can.")
    consent_missing = serializers.BooleanField(
        help_text="Only the consent is missing: manage_messaging may send it anyway."
    )


def draft_of(values: dict[str, Any]) -> Draft:
    return Draft(
        client=values["client"],
        booking=values.get("booking"),
        channel=values["channel"],
        subject=values["subject"],
        text=values["text"],
        ignore_consent=values["ignore_consent"],
    )


class SendPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=SendPreviewInputSerializer, responses=SendPreviewSerializer)
    def post(self, request: Request) -> Response:
        """The editor of a manual message: a template filled in, the counter and who gets it."""
        data = SendPreviewInputSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        values = data.validated_data
        check_may_send(current_membership(request), values["client"], values.get("booking"))
        if values["template"]:
            values["subject"], values["text"] = template_text(
                values["client"], values.get("booking"), values["template"], values["channel"]
            )
        result = preview(draft_of(values))
        return Response(
            SendPreviewSerializer(
                {
                    "subject": values["subject"],
                    "text": values["text"],
                    "sent_text": result.text,
                    "sms": result.sms
                    and sms_count_data(result.sms, messaging_settings(values["client"].tenant)),
                    "to": result.to,
                    "problem": result.problem,
                    "consent_missing": result.consent_missing,
                }
            ).data
        )


class SendView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=DraftSerializer, responses={201: VisitMessageSerializer})
    def post(self, request: Request) -> Response:
        """Sends a manual message now. The answer is the message with its status: sent, or
        scheduled again when the provider did not answer (it retries)."""
        data = DraftSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        message = send(current_membership(request), draft_of(data.validated_data))
        return Response(VisitMessageSerializer(message).data, status=201)


class ConsentsSerializer(serializers.Serializer[Any]):
    sms = serializers.BooleanField()
    email = serializers.BooleanField()


class ClientMessagesSerializer(serializers.Serializer[Any]):
    messages = VisitMessageSerializer(many=True)
    consents = ConsentsSerializer(help_text="Her current consents to notifications.")


class ClientMessagesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ClientMessagesSerializer)
    def get(self, request: Request, client_id: int) -> Response:
        """A client's messages, newest first, and her consents to notifications."""
        clients = Client.objects.filter(tenant=current_membership(request).tenant)
        client = get_object_or_404(clients, pk=client_id)
        return Response(
            ClientMessagesSerializer(
                {
                    "messages": Message.objects.filter(client=client).order_by("-due_at", "-pk"),
                    "consents": {
                        "sms": has_notification_consent(client, Channel.SMS),
                        "email": has_notification_consent(client, Channel.EMAIL),
                    },
                }
            ).data
        )
