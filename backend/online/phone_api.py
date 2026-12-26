"""The public page's phone check: the code, the remembered phone and "Wyloguj" (ADR 017)."""

import re
import uuid
from typing import Any

from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.request import Request
from rest_framework.response import Response

from clients.text import normalise_phone
from core.auth_api import client_ip

from . import phone_checks, turnstile
from .models import RememberedPhone
from .phone_checks import CodeProblem, CodeRefused
from .public_api import PublicView

POLISH_NUMBER = re.compile(r"\+48\d{9}")
NOT_A_PERSON = "not_a_person"


def problem_text(problem: str) -> str:
    return {
        CodeProblem.PHONE_LIMIT: _(
            "Too many codes went to this number. Try again in an hour or call the salon."
        ),
        CodeProblem.DAILY_LIMIT: _("We cannot send a code now. Call the salon to book a visit."),
        CodeProblem.NOT_SENT: _("The SMS was not sent. Check the number or call the salon."),
        CodeProblem.WRONG_CODE: _("This is not the code from the SMS."),
        CodeProblem.CODE_ENDED: _("This code no longer works. Ask for a new one."),
        NOT_A_PERSON: _("We could not check that you are a person. Try again in a moment."),
    }[problem]


STATUSES = {
    CodeProblem.PHONE_LIMIT: status.HTTP_429_TOO_MANY_REQUESTS,
    CodeProblem.DAILY_LIMIT: status.HTTP_429_TOO_MANY_REQUESTS,
    CodeProblem.NOT_SENT: status.HTTP_503_SERVICE_UNAVAILABLE,
}


class PublicRefused(APIException):
    """An answer the page can tell apart by its code: ``{"detail": …, "code": …}``."""

    def __init__(self, problem: str) -> None:
        self.status_code = STATUSES.get(problem, status.HTTP_400_BAD_REQUEST)  # type: ignore[call-overload]
        super().__init__({"detail": problem_text(problem), "code": str(problem)})


class PhoneRefusalSerializer(serializers.Serializer[Any]):
    detail = serializers.CharField()
    code = serializers.ChoiceField(
        choices=[*(problem.value for problem in CodeProblem), NOT_A_PERSON]
    )


class PhoneCheckInputSerializer(serializers.Serializer[Any]):
    phone = serializers.CharField(max_length=30, help_text="A Polish number.")
    turnstile_token = serializers.CharField(max_length=2048)

    def validate_phone(self, phone: str) -> str:
        try:
            number = normalise_phone(phone)
        except ValueError:
            number = ""
        # Codes abroad cost many times more, which is what robots look for.
        if not POLISH_NUMBER.fullmatch(number):
            raise serializers.ValidationError(_("Enter a Polish phone number: 9 digits."))
        return number


class PhoneCheckSerializer(serializers.Serializer[Any]):
    id = serializers.UUIDField()
    expires_at = serializers.DateTimeField()


class ConfirmCodeSerializer(serializers.Serializer[Any]):
    code = serializers.RegexField(r"^[0-9]{6}$")
    remember = serializers.BooleanField(
        default=False, help_text="For six months; otherwise until the browser is closed."
    )


class OnlineClientSerializer(serializers.Serializer[Any]):
    phone = serializers.CharField(help_text="E.164. Empty: this browser proved no phone.")
    first_name = serializers.CharField(help_text="Empty until she books from this browser.")
    last_name = serializers.CharField()


def client_data(phone: RememberedPhone | None) -> dict[str, str]:
    client = phone.client if phone else None
    return {
        "phone": phone.phone if phone else "",
        # Not from other cards with the number: the page never says that a number is known.
        "first_name": client.first_name if client else "",
        "last_name": client.last_name if client else "",
    }


REFUSED = {400: PhoneRefusalSerializer, 429: PhoneRefusalSerializer, 503: PhoneRefusalSerializer}


@method_decorator(csrf_protect, name="dispatch")
class PhoneCheckView(PublicView):
    throttle_scope = "online_code"

    @extend_schema(
        operation_id="online_phone_check_create",
        request=PhoneCheckInputSerializer,
        responses={201: PhoneCheckSerializer, **REFUSED},
    )
    def post(self, request: Request, salon: str) -> Response:
        """Sends a code. The answer is the same for a known, an unknown and a blocked number."""
        data = PhoneCheckInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if not turnstile.is_person(data.validated_data["turnstile_token"], client_ip(request)):
            raise PublicRefused(NOT_A_PERSON)
        try:
            check = phone_checks.send_code(self.online, data.validated_data["phone"])
        except CodeRefused as refused:
            raise PublicRefused(refused.problem) from None
        return Response(PhoneCheckSerializer(check).data, status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class ConfirmCodeView(PublicView):
    @extend_schema(
        operation_id="online_phone_check_confirm",
        request=ConfirmCodeSerializer,
        responses={200: OnlineClientSerializer, 400: PhoneRefusalSerializer},
    )
    def post(self, request: Request, salon: str, check_id: uuid.UUID) -> Response:
        """A right code gives this browser a cookie that proves the phone."""
        data = ConfirmCodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            check = phone_checks.confirm_code(self.salon, check_id, data.validated_data["code"])
        except CodeRefused as refused:
            raise PublicRefused(refused.problem) from None
        response = Response()
        phone = phone_checks.remember(
            request._request, response, check, for_long=data.validated_data["remember"]
        )
        response.data = OnlineClientSerializer(client_data(phone)).data
        return response


# The page reads this first, so it gets the CSRF cookie for everything it sends later.
@method_decorator(ensure_csrf_cookie, name="dispatch")
class OnlineClientView(PublicView):
    @extend_schema(operation_id="online_me_retrieve", responses=OnlineClientSerializer)
    def get(self, request: Request, salon: str) -> Response:
        """Who this browser is remembered as; the six months start again."""
        phone = phone_checks.proved_phone(request._request, self.salon)
        response = Response(OnlineClientSerializer(client_data(phone)).data)
        response["Cache-Control"] = "no-store"
        if phone is not None:
            phone_checks.extend(request._request, response, phone)
        return response


@method_decorator(csrf_protect, name="dispatch")
class OnlineLogoutView(PublicView):
    @extend_schema(operation_id="online_logout_create", request=None, responses={204: None})
    def post(self, request: Request, salon: str) -> Response:
        response = Response(status=status.HTTP_204_NO_CONTENT)
        phone_checks.forget(request._request, response, self.salon)
        return response
