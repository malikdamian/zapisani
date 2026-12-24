"""Manual messages ("Wyślij SMS" / "Wyślij e-mail") and a client's messages for her card."""

from dataclasses import replace
from typing import Any

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import Booking, BookingStatus, WaitlistEntry
from clients.models import Client, ConsentPurpose
from core.api import TenantScopedSerializer
from core.permissions import ReadsClients, current_membership
from staff.models import StaffMember

from .api import SmsCountSerializer, check_variables, sms_count_data
from .manual import Draft, Offer, check_may_send, preview, send, template_text
from .models import VISIT_TEMPLATE_KIND_CHOICES, Channel, Message
from .recipients import has_consent
from .templates import DEFAULTS, messaging_settings
from .visits_api import VisitMessageSerializer


class OfferSerializer(TenantScopedSerializer[None]):
    entry = serializers.PrimaryKeyRelatedField(queryset=WaitlistEntry.objects.all())
    staff_member = serializers.PrimaryKeyRelatedField(queryset=StaffMember.objects.all())
    starts_at = serializers.DateTimeField()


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
    offer = OfferSerializer(
        required=False,
        allow_null=True,
        help_text="A freed time for a waiting client, who gets the message. It fills the"
        " variables, and sending notes it on her waitlist entry.",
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
        booking, offer = attrs.get("booking"), attrs.get("offer")
        if offer is not None:
            if booking is not None:
                raise serializers.ValidationError(
                    {"offer": [_("Choose the visit or the offered time, not both.")]}
                )
            attrs["client"] = offer["entry"].client
        elif booking is not None:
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
        choices=VISIT_TEMPLATE_KIND_CHOICES,
        required=False,
        allow_blank=True,
        default="",
        help_text="Start from this template: its text, filled in, replaces ``text``.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        if attrs["template"] and (attrs["template"], attrs["channel"]) not in DEFAULTS:
            raise serializers.ValidationError(
                {"template": [_("There is no such template for this channel.")]}
            )
        return attrs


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
    empty_variables = serializers.ListField(
        child=serializers.CharField(),
        help_text="Variables in the text without a value, e.g. telefon_salonu when the settings"
        " have no phone. The message cannot go with them.",
    )


def draft_of(values: dict[str, Any]) -> Draft:
    return Draft(
        client=values["client"],
        booking=values.get("booking"),
        channel=values["channel"],
        subject=values["subject"],
        text=values["text"],
        ignore_consent=values["ignore_consent"],
        offer=Offer(**values["offer"]) if values.get("offer") else None,
    )


class SendPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=SendPreviewInputSerializer, responses=SendPreviewSerializer)
    def post(self, request: Request) -> Response:
        """The editor of a manual message: a template filled in, the counter and who gets it."""
        data = SendPreviewInputSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        values = data.validated_data
        draft = draft_of(values)
        check_may_send(current_membership(request), draft.booking, draft.offer)
        if values["template"]:
            subject, text = template_text(
                draft.client, draft.booking, values["template"], draft.channel, draft.offer
            )
            draft = replace(draft, subject=subject, text=text)
        result = preview(draft)
        return Response(
            SendPreviewSerializer(
                {
                    "subject": draft.subject,
                    "text": draft.text,
                    "sent_text": result.text,
                    "sms": result.sms
                    and sms_count_data(result.sms, messaging_settings(draft.client.tenant)),
                    "to": result.to,
                    "problem": result.problem,
                    "consent_missing": result.consent_missing,
                    "empty_variables": result.empty_variables,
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
    permission_classes = [IsAuthenticated, ReadsClients]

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
                        "sms": has_consent(client, Channel.SMS, ConsentPurpose.NOTIFICATIONS),
                        "email": has_consent(client, Channel.EMAIL, ConsentPurpose.NOTIFICATIONS),
                    },
                }
            ).data
        )
