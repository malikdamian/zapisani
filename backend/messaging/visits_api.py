"""The messages of a visit, for the visit panel (DECISIONS.md "SMS / e-mail"): anyone who sees
the visit and the client's phone sees its messages; anyone who can change it can send or skip
its message after the visit."""

from typing import Any

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import Booking, BookingStatus
from bookings.visits import check_may_change, visible_visits
from core.api import TenantScopedModelSerializer
from core.permissions import current_membership, sees_visit_details

from .after_visit import after_visit_messages, planned, send_after_visit_now, skip_after_visit
from .models import Message, MessageStatus


class VisitMessageSerializer(TenantScopedModelSerializer[Message]):
    """A message as the visit panel and the client card show it."""

    class Meta:
        model = Message
        fields = [
            "id",
            "kind",
            "channel",
            "status",
            "recipient",
            "subject",
            "text",
            "parts",
            "error",
            "due_at",
            "sent_at",
            "delivered_at",
            "created_at",
        ]
        read_only_fields = fields


class PlannedSerializer(serializers.Serializer[Any]):
    due_at = serializers.DateTimeField(
        allow_null=True, help_text="Empty: not planned (the mode is off), only sent by hand."
    )
    channel = serializers.CharField()
    problem = serializers.CharField(help_text="Why it will be skipped; empty when it will go.")


class VisitMessagesSerializer(serializers.Serializer[Any]):
    messages = VisitMessageSerializer(many=True)
    after_visit = PlannedSerializer(
        allow_null=True,
        help_text="The message after the visit that is not created yet, for a closed visit.",
    )


class AfterVisitActionSerializer(serializers.Serializer[None]):
    send = serializers.BooleanField(help_text='True: "Wyślij teraz"; false: "Pomiń".')


def visit_messages(booking: Booking) -> dict[str, Any]:
    return {
        "messages": Message.objects.filter(booking=booking).order_by("due_at", "pk"),
        "after_visit": planned(booking),
    }


class VisitMessagesView(APIView):
    permission_classes = [IsAuthenticated]

    def booking(self, request: Request, booking_id: int) -> Booking:
        membership = current_membership(request)
        if not sees_visit_details(membership):
            raise PermissionDenied(_("You cannot see the messages of visits."))
        visits = visible_visits(
            membership, Booking.objects.filter(tenant=membership.tenant)
        ).exclude(status=BookingStatus.DELETED)
        return get_object_or_404(visits, pk=booking_id)

    @extend_schema(responses=VisitMessagesSerializer)
    def get(self, request: Request, booking_id: int) -> Response:
        """The visit's messages, oldest first, and the message after the visit still to come."""
        booking = self.booking(request, booking_id)
        return Response(VisitMessagesSerializer(visit_messages(booking)).data)


class AfterVisitActionView(VisitMessagesView):
    http_method_names = ["post", "options"]

    @extend_schema(request=AfterVisitActionSerializer, responses=VisitMessagesSerializer)
    def post(self, request: Request, booking_id: int) -> Response:
        """The buttons "Wyślij teraz" and "Pomiń" for the message after a closed visit."""
        data = AfterVisitActionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = current_membership(request)
        with transaction.atomic():
            booking = self.booking(request, booking_id)
            people = booking.items.values_list("staff_member_id", flat=True)
            # A message changes nothing of the visit, so its time does not matter here.
            check_may_change(membership, people, [])
            if data.validated_data["send"]:
                send_after_visit_now(booking, membership.user)
            else:
                waiting = after_visit_messages(booking).filter(status=MessageStatus.SCHEDULED)
                if planned(booking) is None and not waiting.exists():
                    raise serializers.ValidationError(
                        {"detail": _("This visit has no message after the visit to skip.")}
                    )
                skip_after_visit(booking, membership.user, _("Skipped by hand."))
        return Response(VisitMessagesSerializer(visit_messages(booking)).data)
