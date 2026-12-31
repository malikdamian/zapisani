"""Booking, "Twoje wizyty" and the link to one visit (ADR 016 and 017)."""

from typing import Any

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import CANCELLED_STATUSES, Booking

from . import visits
from .links import visit_key
from .models import OnlineBookingSettings, RememberedPhone
from .phone_checks import proved_phone
from .public_api import MAX_SERVICES, PublicView, chosen_people, chosen_services
from .refusals import PublicRefused
from .visits import OnlineVisit, VisitNotPossible, VisitProblem

MAX_NOTE = 200
# In a header and not in the address, so the key does not reach the server's logs.
LINK_HEADER = "Visit-Key"

STATUSES = {
    VisitProblem.PHONE_NEEDED: status.HTTP_401_UNAUTHORIZED,
    VisitProblem.BLOCKED: status.HTTP_403_FORBIDDEN,
    VisitProblem.TAKEN: status.HTTP_409_CONFLICT,
    VisitProblem.OVERLAPPING: status.HTTP_409_CONFLICT,
    VisitProblem.LINK_ENDED: status.HTTP_404_NOT_FOUND,
}


def refused(problem: VisitProblem) -> PublicRefused:
    detail = {
        VisitProblem.PHONE_NEEDED: _("Confirm your phone number with a code."),
        VisitProblem.BLOCKED: _("Call the salon to book this visit."),
        VisitProblem.TOO_MANY_VISITS: _(
            "You already have the most visits that can be booked online. Call the salon to book "
            "another one."
        ),
        VisitProblem.SAME_SERVICE: _(
            "You already have a visit with this service around this day. Call the salon to book "
            "another one."
        ),
        VisitProblem.OVERLAPPING: _("You already have a visit at this time. Choose another hour."),
        VisitProblem.TAKEN: _("Somebody has just taken this hour. Choose another one."),
        VisitProblem.LINK_ENDED: _("This link no longer works."),
        VisitProblem.TOO_LATE: _(
            "It is too late to cancel online. Call the salon to cancel the visit."
        ),
    }[problem]
    return PublicRefused(problem, detail, STATUSES.get(problem, status.HTTP_400_BAD_REQUEST))


class VisitRefusalSerializer(serializers.Serializer[Any]):
    detail = serializers.CharField()
    code = serializers.ChoiceField(choices=[problem.value for problem in VisitProblem])


class BookVisitSerializer(serializers.Serializer[Any]):
    request_key = serializers.UUIDField(
        help_text="Made by the page for each visit. Sent again, it returns the same visit."
    )
    services = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        max_length=MAX_SERVICES,
        help_text="In the order they are done.",
    )
    person = serializers.IntegerField(
        required=False, allow_null=True, help_text="Without it: anyone."
    )
    starts_at = serializers.DateTimeField()
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    note = serializers.CharField(max_length=MAX_NOTE, required=False, allow_blank=True, default="")
    wants_promotions = serializers.BooleanField(
        default=False, help_text="Consent to promotions by SMS. False changes nothing."
    )


class VisitServiceSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    name = serializers.CharField()


class OnlineVisitSerializer(serializers.Serializer[Any]):
    key = serializers.CharField(help_text=f"For the {LINK_HEADER} header.")
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    services = VisitServiceSerializer(many=True)
    people = serializers.ListField(child=serializers.CharField())
    price = serializers.DecimalField(max_digits=8, decimal_places=2)
    price_max = serializers.DecimalField(
        max_digits=8, decimal_places=2, allow_null=True, help_text="Set for a price range."
    )
    is_cancelled = serializers.BooleanField()
    cancel_until = serializers.DateTimeField(
        allow_null=True, help_text="Empty: it cannot be cancelled online any more."
    )


def visit_data(online: OnlineBookingSettings, booking: Booking) -> dict[str, Any]:
    items = sorted(booking.items.all(), key=lambda item: (item.starts_at, item.position))
    start = items[0].starts_at
    until = visits.cancel_until(online, start)
    can_cancel = booking.status in visits.OPEN_STATUSES and timezone.now() <= until
    ranged = any(item.price_max is not None for item in items)
    return {
        "key": visit_key(booking),
        "starts_at": start,
        "ends_at": max(item.ends_at for item in items),
        "services": [{"id": item.service_id, "name": item.service.name} for item in items],
        "people": list(dict.fromkeys(item.staff_member.first_name for item in items)),
        "price": sum(item.price for item in items),
        "price_max": sum(item.price_max or item.price for item in items) if ranged else None,
        "is_cancelled": booking.status in CANCELLED_STATUSES,
        "cancel_until": until if can_cancel else None,
    }


class VisitsPublicView(PublicView):
    def phone(self, request: Request) -> RememberedPhone:
        phone = proved_phone(request._request, self.salon)
        if phone is None:
            raise refused(VisitProblem.PHONE_NEEDED)
        return phone

    def answer(self, booking: Booking, status_code: int = status.HTTP_200_OK) -> Response:
        data = OnlineVisitSerializer(visit_data(self.online, booking)).data
        return Response(data, status=status_code, headers={"Cache-Control": "no-store"})


@method_decorator(csrf_protect, name="dispatch")
class OnlineBookingsView(VisitsPublicView):
    @extend_schema(
        operation_id="online_bookings_create",
        request=BookVisitSerializer,
        responses={
            201: OnlineVisitSerializer,
            **dict.fromkeys((400, 401, 403, 409), VisitRefusalSerializer),
        },
    )
    def post(self, request: Request, salon: str) -> Response:
        """Books a visit for the phone this browser proved."""
        phone = self.phone(request)
        data = BookVisitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        given = data.validated_data
        services = chosen_services(self.salon, given["services"])
        visit = OnlineVisit(
            services=services,
            people=chosen_people(self.salon, services, given.get("person")),
            starts_at=given["starts_at"],
            first_name=given["first_name"],
            last_name=given["last_name"],
            note=given["note"],
            wants_promotions=given["wants_promotions"],
        )
        try:
            booking = visits.book(self.online, phone, given["request_key"], visit)
        except VisitNotPossible as error:
            raise refused(error.problem) from None
        return self.answer(booking, status.HTTP_201_CREATED)


class OwnVisitsView(VisitsPublicView):
    @extend_schema(
        operation_id="online_visits_list",
        responses={200: OnlineVisitSerializer(many=True), 401: VisitRefusalSerializer},
    )
    def get(self, request: Request, salon: str) -> Response:
        """ "Twoje wizyty": those ahead, the next one first, and then the last ten."""
        own = visits.own_visits(self.phone(request))
        rows = [visit_data(self.online, booking) for booking in own]
        data = OnlineVisitSerializer(rows, many=True).data
        return Response(data, headers={"Cache-Control": "no-store"})


KEY_PARAMETER = OpenApiParameter(
    LINK_HEADER, str, OpenApiParameter.HEADER, required=True, description="From the visit's link."
)


class LinkedVisitView(VisitsPublicView):
    @extend_schema(
        operation_id="online_visit_retrieve",
        parameters=[KEY_PARAMETER],
        responses={200: OnlineVisitSerializer, 404: VisitRefusalSerializer},
    )
    def get(self, request: Request, salon: str) -> Response:
        """Only shows the visit, so a preview of the link cannot cancel anything."""
        try:
            visit = visits.visit_of_link(self.salon, request.headers.get(LINK_HEADER, ""))
        except VisitNotPossible as error:
            raise refused(error.problem) from None
        return self.answer(visit)


@method_decorator(csrf_protect, name="dispatch")
class CancelVisitView(VisitsPublicView):
    @extend_schema(
        operation_id="online_visit_cancel",
        parameters=[KEY_PARAMETER],
        request=None,
        responses={
            200: OnlineVisitSerializer,
            **dict.fromkeys((400, 404), VisitRefusalSerializer),
        },
    )
    def post(self, request: Request, salon: str) -> Response:
        try:
            visit = visits.cancel(self.online, request.headers.get(LINK_HEADER, ""))
        except VisitNotPossible as error:
            raise refused(error.problem) from None
        return self.answer(visit)
