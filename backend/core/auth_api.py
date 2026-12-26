"""Session login for the SPA (same domain, Django session + CSRF cookie)."""

from typing import Any

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.decorators import method_decorator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle, ScopedRateThrottle
from rest_framework.views import APIView

from . import emails, login_throttle
from .models import Membership, Perm, Role, Tenant, User
from .permissions import current_membership
from .tenancy import get_active_membership
from .tokens import invitation_token_generator, password_reset_token_generator


def client_ip(request: Request) -> str:
    """The address the throttles use too: only a proxy of our own can name another one."""
    return str(BaseThrottle().get_ident(request) or "")


class LoginSerializer(serializers.Serializer[None]):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


class PasswordResetSerializer(serializers.Serializer[None]):
    email = serializers.EmailField()


class SetPasswordSerializer(serializers.Serializer[None]):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)

    default_error_messages = {"invalid_link": _("This link is invalid or has expired.")}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(attrs["uid"])))
        except TypeError, ValueError, OverflowError, User.DoesNotExist:
            self.fail("invalid_link")
        token = attrs["token"]
        if not (
            password_reset_token_generator.check_token(user, token)
            or invitation_token_generator.check_token(user, token)
        ):
            self.fail("invalid_link")
        try:
            validate_password(attrs["password"], user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)}) from error
        attrs["user"] = user
        return attrs


class TenantSummarySerializer(serializers.Serializer[Tenant]):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()


class MeSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField(source="user.id")
    email = serializers.EmailField(source="user.email")
    first_name = serializers.CharField(source="user.first_name")
    last_name = serializers.CharField(source="user.last_name")
    role = serializers.ChoiceField(choices=Role.choices, source="membership.role")
    permissions = serializers.ListField(
        child=serializers.ChoiceField(choices=Perm.choices), source="membership.permissions"
    )
    tenant = TenantSummarySerializer(source="membership.tenant")
    staff_member = serializers.SerializerMethodField(
        help_text="The person in the schedule linked to this account."
    )

    def get_staff_member(self, data: dict[str, Any]) -> int | None:
        # The reverse one-to-one raises an AttributeError subclass when no person is linked.
        person = getattr(data["membership"], "staff_member", None)
        return person.pk if person is not None else None


def me_data(user: User, membership: Membership) -> dict[str, Any]:
    return MeSerializer({"user": user, "membership": membership}).data


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    """Sets the ``csrftoken`` cookie. The SPA sends it back in the ``X-CSRFToken`` header."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={204: None})
    def get(self, request: Request) -> Response:
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=LoginSerializer, responses={200: MeSerializer})
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = User.objects.normalize_email(serializer.validated_data["email"])
        ip = client_ip(request)

        if login_throttle.is_locked(email, ip):
            return Response(
                {"detail": _("Too many failed attempts. Try again in 15 minutes.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        user = authenticate(request, email=email, password=serializer.validated_data["password"])
        if user is None:
            login_throttle.record_failure(email, ip)
            return Response(
                {"detail": _("Invalid e-mail or password.")}, status=status.HTTP_400_BAD_REQUEST
            )
        membership = get_active_membership(user)
        if membership is None:
            raise PermissionDenied(_("Your account is not active in any business."))

        login_throttle.clear(email, ip)
        login(request._request, user)
        return Response(me_data(user, membership))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeUpdateSerializer(serializers.Serializer[None]):
    # The length of first_name and last_name on Django's user model.
    first_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    last_name = serializers.CharField(max_length=150, allow_blank=True, required=False)


class MeView(APIView):
    """The person logged in; ``PATCH`` changes their own name."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: MeSerializer})
    def get(self, request: Request) -> Response:
        membership = current_membership(request)
        return Response(me_data(membership.user, membership))

    @extend_schema(request=MeUpdateSerializer, responses={200: MeSerializer})
    def patch(self, request: Request) -> Response:
        membership = current_membership(request)
        data = MeUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = membership.user
        for field, value in data.validated_data.items():
            setattr(user, field, value)
        user.save(update_fields=list(data.validated_data))
        return Response(me_data(user, membership))


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetView(APIView):
    """Always answers 202, so nobody can find out which e-mails have an account."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetSerializer, responses={202: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = User.objects.normalize_email(serializer.validated_data["email"])
        user = User.objects.filter(email=email, is_active=True).first()
        if user is not None and get_active_membership(user) is not None:
            emails.send_password_reset(user)
        return Response(status=status.HTTP_202_ACCEPTED)


@method_decorator(csrf_protect, name="dispatch")
class SetPasswordView(APIView):
    """Sets a password from a reset or invitation link. Other sessions of the user end."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "set_password"

    @extend_schema(request=SetPasswordSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = SetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        user.set_password(serializer.validated_data["password"])
        user.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)
