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
from .care_visits import CareState, restore_care, send_care_now, skip_care, visit_care
from .models import CareMessage, CareMoment, Message, MessageStatus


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


class VisitCareSerializer(serializers.Serializer[Any]):
    """One piece of advice in the visit panel."""

    care_message = serializers.IntegerField(source="message.pk")
    care_set = serializers.CharField(source="message.care_set.name")
    moment = serializers.ChoiceField(choices=CareMoment.choices, source="message.moment")
    days = serializers.IntegerField(allow_null=True, source="message.days")
    hours = serializers.IntegerField(allow_null=True, source="message.hours")
    state = serializers.ChoiceField(choices=CareState.choices)
    status = serializers.CharField(help_text="The status of the message that went, else empty.")
    channel = serializers.CharField(allow_blank=True)
    due_at = serializers.DateTimeField(
        allow_null=True, help_text="When it goes or went; empty before the visit is closed."
    )
    problem = serializers.CharField(
        help_text="Why it was or will be skipped, or will not go; else empty."
    )
    text = serializers.CharField(help_text="The advice, for staff who tell the client themselves.")
    can_skip = serializers.BooleanField()
    can_restore = serializers.BooleanField()
    can_send = serializers.BooleanField()


class CareActionSerializer(serializers.Serializer[None]):
    action = serializers.ChoiceField(
        choices=[("skip", "Skip"), ("restore", "Restore"), ("send", "Send now")],
        help_text="send: only advice after a closed visit.",
    )


class VisitMessagesSerializer(serializers.Serializer[Any]):
    messages = VisitMessageSerializer(many=True)
    care = VisitCareSerializer(many=True, help_text="The advice, in the order it goes.")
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
        "care": visit_care(booking),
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


class CareActionView(VisitMessagesView):
    http_method_names = ["post", "options"]

    @extend_schema(request=CareActionSerializer, responses=VisitMessagesSerializer)
    def post(self, request: Request, booking_id: int, care_message_id: int) -> Response:
        """The buttons "Pomiń", "Przywróć" and "Wyślij teraz" for one piece of advice."""
        data = CareActionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = current_membership(request)
        with transaction.atomic():
            booking = self.booking(request, booking_id)
            people = booking.items.values_list("staff_member_id", flat=True)
            check_may_change(membership, people, [])
            message = get_object_or_404(
                CareMessage.objects.for_tenant(membership.tenant), pk=care_message_id
            )
            if data.validated_data["action"] == "send":
                send_care_now(booking, message, membership.user)
            elif data.validated_data["action"] == "restore":
                restore_care(booking, message)
            else:
                skip_care(booking, message, membership.user, _("Skipped by hand."))
        return Response(VisitMessagesSerializer(visit_messages(booking)).data)
