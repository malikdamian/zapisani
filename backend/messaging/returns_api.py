"""The SMS from the list "Czas na wizytę" (RET-5, RET-6): one by hand, and what came of them."""

from typing import Any

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Client
from core.models import Perm
from core.permissions import HasPerm, current_membership

from .api import SmsCountSerializer, sms_count_data
from .returns import preview_return_sms, results, send_return_sms
from .templates import messaging_settings
from .visits_api import VisitMessageSerializer


class ReturnPreviewSerializer(serializers.Serializer[Any]):
    text = serializers.CharField(help_text="As it goes, with the line about resigning.")
    sms = SmsCountSerializer()
    to = serializers.CharField(help_text="Her phone; empty when the SMS cannot go to her.")
    problem = serializers.CharField(help_text="Why it cannot go; empty when it can.")
    recent_promotion_at = serializers.DateTimeField(
        allow_null=True,
        help_text="She has a promotion within the salon's limit of days: only a warning.",
    )
    goes_at = serializers.DateTimeField(
        allow_null=True, help_text="In the quiet hours: when it will go. Empty: now."
    )


class ReturnSmsView(APIView):
    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_ALL_BOOKINGS)]

    def client_of(self, request: Request, client_id: int) -> Client:
        clients = Client.objects.for_tenant(current_membership(request).tenant)
        return get_object_or_404(clients.select_related("tenant"), pk=client_id)

    @extend_schema(responses=ReturnPreviewSerializer)
    def get(self, request: Request, client_id: int) -> Response:
        """The SMS that would go to a client of the list."""
        client = self.client_of(request, client_id)
        preview = preview_return_sms(client, timezone.now())
        body = {
            "text": preview.text,
            "sms": sms_count_data(preview.sms, messaging_settings(client.tenant)),
            "to": preview.to,
            "problem": preview.problem,
            "recent_promotion_at": preview.recent_promotion_at,
            "goes_at": preview.goes_at,
        }
        return Response(ReturnPreviewSerializer(body).data)

    @extend_schema(request=None, responses={201: VisitMessageSerializer})
    def post(self, request: Request, client_id: int) -> Response:
        """Sends it now, or plans it for the end of the quiet hours."""
        membership = current_membership(request)
        message = send_return_sms(self.client_of(request, client_id), membership.user)
        return Response(VisitMessageSerializer(message).data, status=201)


class ReturnSmsSummarySerializer(serializers.Serializer[Any]):
    sent = serializers.IntegerField(help_text="SMS of the last 30 days.")
    booked = serializers.IntegerField(
        help_text="Clients who got a visit within 14 days after the SMS."
    )


class ReturnSmsSummaryView(APIView):
    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_ALL_BOOKINGS)]

    @extend_schema(responses=ReturnSmsSummarySerializer)
    def get(self, request: Request) -> Response:
        """The invitations of the last 30 days and the clients who booked after them."""
        found = results(current_membership(request).tenant, timezone.now())
        return Response(ReturnSmsSummarySerializer(found).data)
