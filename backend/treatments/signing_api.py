"""Forms of a visit for the salon (``bookings/{id}/forms/``) and the device the client holds
(``signing/``), which works also while the login is locked (ADR 014)."""

from typing import Any

from django.db import models
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import serializers, status, viewsets
from rest_framework.exceptions import NotAuthenticated, NotFound, Throttled
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import Booking
from bookings.visits import visible_visits, visit_day
from core import login_throttle
from core.api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.auth_api import client_ip
from core.models import User
from core.permissions import current_membership

from . import device_lock, phone
from .models import (
    FormVersion,
    GuardianRole,
    SignedForm,
    SigningMode,
    SigningSession,
    SigningStatus,
)
from .signed_forms import (
    Answer,
    ClientContent,
    ClientForm,
    GuardianPart,
    SigningClosed,
    Submission,
    client_content,
    end_without_guardian,
    previous_form,
    sign,
)
from .signing import (
    cancel,
    check_pin,
    hand_over,
    may_hand_over,
    missing_for_client,
    missing_versions,
    needed_versions,
    pin_works,
    valid_forms,
    waiting_session,
)
from .templates import treatment_settings
from .templates_api import BLOCKS
from .visit_states import VisitFormState, visit_state


class NeededFormSerializer(serializers.Serializer[None]):
    version = serializers.IntegerField()
    name = serializers.CharField()
    previous_on = serializers.DateField(
        allow_null=True,
        help_text="The day she signed this content before, when she can use those answers again.",
    )


class WaitingFormSerializer(serializers.Serializer[SigningSession]):
    mode = serializers.ChoiceField(choices=SigningMode.choices)
    created_at = serializers.DateTimeField()
    opened_at = serializers.DateTimeField(
        allow_null=True, help_text="When a phone opened the code. Null on this device."
    )
    expires_at = serializers.DateTimeField()
    handed_over_by = serializers.SerializerMethodField()

    def get_handed_over_by(self, session: SigningSession) -> str:
        user: User = session.handed_over_by
        return user.get_full_name() or user.email


class SignedRowSerializer(TenantScopedModelSerializer[SignedForm]):
    """That a form is signed, for whoever sees the visit; the answers are in ``signed-forms/``."""

    name = serializers.CharField(source="version.template.name", read_only=True)
    needs_check = serializers.BooleanField(read_only=True)

    class Meta:
        model = SignedForm
        fields = ["id", "name", "signed_at", "needs_check", "decision", "sealed_until"]
        read_only_fields = fields


class SalonData(models.TextChoices):
    ADDRESS = "adres_salonu", "The address of the salon"
    PHONE = "telefon_salonu", "The phone of the salon"


class VisitFormsSerializer(serializers.Serializer[None]):
    state = serializers.ChoiceField(choices=VisitFormState.choices, allow_null=True)
    needed = NeededFormSerializer(many=True, help_text="Approved forms that nobody signed yet.")
    signed = SignedRowSerializer(many=True)
    waiting = WaitingFormSerializer(allow_null=True)
    may_hand_over = serializers.BooleanField()
    code_works = serializers.BooleanField(
        help_text="False when the address of the app is this computer, which a phone cannot open."
    )
    missing_salon_data = serializers.ListField(
        child=serializers.ChoiceField(choices=SalonData.choices),
        help_text="Used in the forms and empty, so they cannot be handed over yet.",
    )
    has_signing_pin = serializers.BooleanField(
        help_text="Without the salon's PIN only a password unlocks this device after the client."
    )


class HandOverSerializer(serializers.Serializer[None]):
    mode = serializers.ChoiceField(choices=SigningMode.choices)


class HandedOverSerializer(serializers.Serializer[None]):
    expires_at = serializers.DateTimeField()
    url = serializers.CharField(
        help_text="The address in the QR code. Only in this answer: the server keeps a hash of "
        "its token. Empty on this device.",
        allow_blank=True,
    )


class VisitFormsViewSet(TenantScopedViewSetMixin[Booking], viewsets.GenericViewSet[Booking]):
    """The forms of one visit, for whoever sees the visit."""

    queryset = Booking.objects.select_related("client", "tenant").prefetch_related("items")
    permission_classes = [IsAuthenticated]

    def get_queryset(self) -> models.QuerySet[Booking]:
        return visible_visits(current_membership(self.request), super().get_queryset())

    def _state(self, booking: Booking) -> Response:
        signed = valid_forms(booking)
        day = visit_day(booking)
        needed = []
        versions: list[FormVersion] = []
        if booking.is_active:
            versions = missing_versions(needed_versions(booking), signed)
            for version in versions:
                previous = previous_form(booking.client, version, day)
                needed.append(
                    {
                        "version": version.pk,
                        "name": version.template.name,
                        "previous_on": previous.signed_on if previous else None,
                    }
                )
        return Response(
            VisitFormsSerializer(
                {  # type: ignore[arg-type]
                    "state": visit_state(booking),
                    "needed": needed,
                    "signed": signed,
                    "waiting": waiting_session(booking),
                    "may_hand_over": may_hand_over(current_membership(self.request), booking),
                    "code_works": phone.codes_work(),
                    "missing_salon_data": missing_for_client(booking.tenant, versions),
                    "has_signing_pin": bool(treatment_settings(booking.tenant).signing_pin),
                },
                context=self.get_serializer_context(),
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
        return Response(
            {"expires_at": session.expires_at, "url": phone.code_url(token) if token else ""}
        )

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
    NO_GUARDIAN = "no_guardian", "Ended without a parent"
    CANCELLED = "cancelled", "Cancelled by the salon"
    EXPIRED = "expired", "Not signed in 30 minutes"
    USED = "used", "Another browser opened the code"


def signing_state(session: SigningSession) -> SigningState:
    if session.status == SigningStatus.WAITING:
        return SigningState.OPEN if session.is_open else SigningState.EXPIRED
    return SigningState(session.status)


class PreviousAnswerSerializer(serializers.Serializer[None]):
    question = serializers.CharField()
    answer = serializers.ChoiceField(choices=Answer.choices)
    details = serializers.CharField(allow_blank=True)


class PreviousFormSerializer(serializers.Serializer[SignedForm]):
    signed_on = serializers.DateField()
    answers = serializers.SerializerMethodField()

    @extend_schema_field(PreviousAnswerSerializer(many=True))
    def get_answers(self, form: SignedForm) -> list[dict[str, str]]:
        return [{"question": key, **answer} for key, answer in form.content["answers"].items()]


@extend_schema_field(BLOCKS)
class FilledBlocksField(serializers.JSONField):
    pass


class ClientFormSerializer(serializers.Serializer[ClientForm]):
    version = serializers.IntegerField(source="version.pk")
    name = serializers.CharField(source="version.template.name")
    treatments = serializers.ListField(child=serializers.CharField())
    blocks = FilledBlocksField()
    previous = PreviousFormSerializer(
        allow_null=True, help_text="Her last form with the same content, at most 12 months old."
    )


class ClientContentSerializer(serializers.Serializer[ClientContent]):
    salon = serializers.CharField(source="booking.tenant.name")
    first_name = serializers.CharField(source="booking.client.first_name")
    treatments = serializers.ListField(child=serializers.CharField())
    minor = serializers.BooleanField(
        allow_null=True, help_text="Null: the form has to ask if she is 18 or older."
    )
    common = FilledBlocksField()
    forms = ClientFormSerializer(many=True)


class CurrentSigningSerializer(serializers.Serializer[None]):
    state = serializers.ChoiceField(choices=SigningState.choices)
    locked = serializers.BooleanField(help_text="This login is locked to the form.")
    pin = serializers.BooleanField(help_text="The PIN unlocks it; otherwise only the password.")
    expires_at = serializers.DateTimeField()
    content = ClientContentSerializer(allow_null=True, help_text="Only while the form is open.")


class SentAnswerSerializer(serializers.Serializer[None]):
    question = serializers.CharField(max_length=50)
    answer = serializers.ChoiceField(choices=Answer.choices)
    details = serializers.CharField(max_length=500, allow_blank=True, default="")


class SentGuardianSerializer(serializers.Serializer[None]):
    name = serializers.CharField(max_length=200, allow_blank=True, default="")
    role = serializers.ChoiceField(choices=GuardianRole.choices, allow_blank=True, default="")
    ticked = serializers.ListField(child=serializers.CharField(max_length=50), default=list)
    signature = serializers.CharField(allow_blank=True, default="", help_text="PNG in base64.")


class SignSerializer(serializers.Serializer[None]):
    adult = serializers.BooleanField(
        allow_null=True, default=None, help_text="Needed when ``minor`` of the content is null."
    )
    answers = SentAnswerSerializer(many=True, default=list)
    ticked = serializers.ListField(child=serializers.CharField(max_length=50), default=list)
    signature = serializers.CharField(allow_blank=True, default="", help_text="PNG in base64.")
    guardian = SentGuardianSerializer(allow_null=True, default=None)
    use_previous = serializers.BooleanField(
        default=False, help_text="She started from the answers of her previous form."
    )


def _submission(data: dict[str, Any]) -> Submission:
    guardian = data["guardian"]
    return Submission(
        answers={row["question"]: dict(row) for row in data["answers"]},
        ticked=set(data["ticked"]),
        signature=data["signature"],
        adult=data["adult"],
        guardian=(
            GuardianPart(
                guardian["name"], guardian["role"], set(guardian["ticked"]), guardian["signature"]
            )
            if guardian
            else None
        ),
        use_previous=data["use_previous"],
    )


class UnlockSerializer(serializers.Serializer[None]):
    pin = serializers.CharField(required=False, max_length=6)
    password = serializers.CharField(required=False, trim_whitespace=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if len(attrs) != 1:
            raise serializers.ValidationError(_("Enter the PIN or the password."))
        return attrs


class OpenSerializer(serializers.Serializer[None]):
    token = serializers.CharField(max_length=100)


class SigningViewSet(viewsets.ViewSet):
    """No permission flags here: a locked login has only the form, whoever it belongs to, and the
    client's own phone has no login at all."""

    def get_permissions(self) -> list[BasePermission]:
        return [IsAuthenticated() if self.action == "unlock" else AllowAny()]

    def _locked(self) -> SigningSession | None:
        # A login that ended keeps nothing open.
        if not self.request.user.is_authenticated:
            return None
        return device_lock.locked_to(self.request._request)

    def _signing(self) -> SigningSession:
        signing = self._locked() or phone.opened_on(self.request._request)
        if signing is None:
            if not self.request.user.is_authenticated:
                raise NotAuthenticated
            raise NotFound(_("There is no form open on this device."))
        return signing

    def _current(
        self,
        signing: SigningSession,
        code: int = status.HTTP_200_OK,
        state: SigningState | None = None,
    ) -> Response:
        signing.refresh_from_db()
        state = state or signing_state(signing)
        locked = self._locked() == signing
        content = client_content(signing) if state == SigningState.OPEN else None
        return Response(
            CurrentSigningSerializer(
                {  # type: ignore[arg-type]
                    "state": state,
                    "locked": locked,
                    "pin": locked and pin_works(signing),
                    "expires_at": signing.expires_at,
                    "content": content,
                }
            ).data,
            status=code,
        )

    @extend_schema(operation_id="signing_current", responses=CurrentSigningSerializer)
    def current(self, request: Request) -> Response:
        return self._current(self._signing())

    @extend_schema(
        operation_id="signing_open",
        request=OpenSerializer,
        responses={200: CurrentSigningSerializer, 409: CurrentSigningSerializer},
    )
    def open(self, request: Request) -> Response:
        """Opens a QR code, once. 409 when another browser has it or the form already ended."""
        data = OpenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ip = client_ip(request)
        if phone.too_many_wrong_codes(ip):
            raise Throttled
        try:
            signing, cookie = phone.open_code(data.validated_data["token"])
        except phone.WrongCode:
            phone.count_wrong_code(ip)
            raise NotFound(_("This code does not work.")) from None
        except phone.CodeUsed as used:
            # The page of the same browser, opened again.
            mine = self._locked() or phone.opened_on(request._request)
            if mine == used.signing:
                return self._current(used.signing)
            return self._current(used.signing, status.HTTP_409_CONFLICT, SigningState.USED)
        if not cookie:
            return self._current(signing, status.HTTP_409_CONFLICT)
        if request.user.is_authenticated:
            # The lock already leads to the form, and only the salon ends it.
            device_lock.lock(request._request, signing)
            return self._current(signing)
        response = self._current(signing)
        phone.set_cookie(response, cookie)
        return response

    @extend_schema(
        operation_id="signing_sign",
        request=SignSerializer,
        responses={200: CurrentSigningSerializer, 409: CurrentSigningSerializer},
    )
    def sign(self, request: Request) -> Response:
        """Saves the signed forms. 409 when the form ended before the answers came."""
        signing = self._signing()
        data = SignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = request.META.get("HTTP_USER_AGENT", "")
        try:
            sign(signing, _submission(data.validated_data), device)
        except SigningClosed:
            return self._current(signing, status.HTTP_409_CONFLICT)
        return self._current(signing)

    @extend_schema(
        operation_id="signing_no_guardian",
        request=None,
        responses={200: CurrentSigningSerializer, 409: CurrentSigningSerializer},
    )
    def no_guardian(self, request: Request) -> Response:
        """The client is under 18 and no parent is with her: ends the form, saves no answers."""
        signing = self._signing()
        try:
            end_without_guardian(signing)
        except SigningClosed:
            return self._current(signing, status.HTTP_409_CONFLICT)
        return self._current(signing)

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
