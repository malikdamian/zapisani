"""Forms of a visit for the salon (``bookings/{id}/forms/``) and the device the client holds
(``signing/``), which works also while the login is locked (ADR 014)."""

from typing import Any

from django.db import models
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import Booking
from bookings.visits import visible_visits
from core import login_throttle
from core.api import TenantScopedViewSetMixin
from core.auth_api import client_ip
from core.models import User
from core.permissions import current_membership

from . import device_lock
from .models import SigningMode, SigningSession, SigningStatus
from .signing import (
    cancel,
    check_pin,
    hand_over,
    may_hand_over,
    needed_versions,
    pin_works,
    waiting_session,
)


class NeededFormSerializer(serializers.Serializer[Any]):
    version = serializers.IntegerField(source="pk")
    name = serializers.CharField(source="template.name")


class WaitingFormSerializer(serializers.Serializer[SigningSession]):
    mode = serializers.ChoiceField(choices=SigningMode.choices)
    expires_at = serializers.DateTimeField()
    handed_over_by = serializers.SerializerMethodField()

    def get_handed_over_by(self, session: SigningSession) -> str:
        user: User = session.handed_over_by
        return user.get_full_name() or user.email


class VisitFormsSerializer(serializers.Serializer[None]):
    needed = NeededFormSerializer(many=True)
    waiting = WaitingFormSerializer(allow_null=True)
    may_hand_over = serializers.BooleanField()


class HandOverSerializer(serializers.Serializer[None]):
    mode = serializers.ChoiceField(choices=SigningMode.choices)


class HandedOverSerializer(serializers.Serializer[None]):
    expires_at = serializers.DateTimeField()
    token = serializers.CharField(
        help_text="Only for the QR code, and only in this answer: the server keeps its hash.",
        allow_blank=True,
    )


class VisitFormsViewSet(TenantScopedViewSetMixin[Booking], viewsets.GenericViewSet[Booking]):
    """The forms of one visit, for whoever sees the visit."""

    queryset = Booking.objects.select_related("tenant").prefetch_related("items")
    permission_classes = [IsAuthenticated]

    def get_queryset(self) -> models.QuerySet[Booking]:
        return visible_visits(current_membership(self.request), super().get_queryset())

    def _state(self, booking: Booking) -> Response:
        return Response(
            VisitFormsSerializer(
                {  # type: ignore[arg-type]
                    "needed": needed_versions(booking),
                    "waiting": waiting_session(booking),
                    "may_hand_over": may_hand_over(current_membership(self.request), booking),
                }
            ).data
        )

    @extend_schema(operation_id="bookings_forms_retrieve", responses=VisitFormsSerializer)
    def show(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._state(self.get_object())

    @extend_schema(
        operation_id="bookings_forms_hand_over",
        request=HandOverSerializer,
        responses=HandedOverSerializer,
    )
    def hand_over(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Opens the forms of the visit for 30 minutes. On this device it also locks the login."""
        booking = self.get_object()
        data = HandOverSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        mode = data.validated_data["mode"]
        session, token = hand_over(current_membership(request), booking, mode)
        if mode == SigningMode.DEVICE:
            device_lock.lock(request._request, session)
        return Response({"expires_at": session.expires_at, "token": token})

    @extend_schema(
        operation_id="bookings_forms_cancel", request=None, responses=VisitFormsSerializer
    )
    def cancel(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Ends the waiting form. A device it was open on stays locked until it is unlocked."""
        booking = self.get_object()
        cancel(current_membership(request), booking)
        return self._state(booking)


# --- The device the client holds -----------------------------------------------------------------


class SigningState(models.TextChoices):
    OPEN = "open", "Waiting for the client"
    SIGNED = "signed", "Signed"
    CANCELLED = "cancelled", "Cancelled by the salon"
    EXPIRED = "expired", "Not signed in 30 minutes"


def signing_state(session: SigningSession) -> SigningState:
    if session.status == SigningStatus.WAITING:
        return SigningState.OPEN if session.is_open else SigningState.EXPIRED
    if session.status == SigningStatus.SIGNED:
        return SigningState.SIGNED
    return SigningState.CANCELLED


class CurrentSigningSerializer(serializers.Serializer[None]):
    state = serializers.ChoiceField(choices=SigningState.choices)
    locked = serializers.BooleanField(help_text="This login is locked to the form.")
    pin = serializers.BooleanField(help_text="The PIN unlocks it; otherwise only the password.")
    expires_at = serializers.DateTimeField()


class UnlockSerializer(serializers.Serializer[None]):
    pin = serializers.CharField(required=False, max_length=6)
    password = serializers.CharField(required=False, trim_whitespace=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if len(attrs) != 1:
            raise serializers.ValidationError(_("Enter the PIN or the password."))
        return attrs


class SigningViewSet(viewsets.ViewSet):
    """No permission flags here: a locked login has only the form, whoever it belongs to."""

    permission_classes = [IsAuthenticated]

    def _signing(self) -> SigningSession:
        signing = device_lock.locked_to(self.request._request)
        if signing is None:
            raise NotFound(_("There is no form open on this device."))
        return signing

    @extend_schema(operation_id="signing_current", responses=CurrentSigningSerializer)
    def current(self, request: Request) -> Response:
        signing = self._signing()
        return Response(
            {
                "state": signing_state(signing),
                "locked": True,
                "pin": pin_works(signing),
                "expires_at": signing.expires_at,
            }
        )

    @extend_schema(operation_id="signing_unlock", request=UnlockSerializer, responses={204: None})
    def unlock(self, request: Request) -> Response:
        """Ends the lock with the salon's PIN or the password of the person logged in."""
        signing = self._signing()
        data = UnlockSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if "pin" in data.validated_data:
            check_pin(signing, data.validated_data["pin"])
        else:
            self._check_password(request, data.validated_data["password"])
        device_lock.unlock(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _check_password(self, request: Request, password: str) -> None:
        assert isinstance(request.user, User)
        email, ip = request.user.email, client_ip(request)
        # The same limit as for logging in: the person holding the device may be the client.
        if login_throttle.is_locked(email, ip):
            raise serializers.ValidationError(
                {"password": [_("Too many failed attempts. Try again in 15 minutes.")]}
            )
        if not request.user.check_password(password):
            login_throttle.record_failure(email, ip)
            raise serializers.ValidationError({"password": [_("Wrong password.")]})
        login_throttle.clear(email, ip)
