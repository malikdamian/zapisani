"""What the public booking page reads without a login (ADR 016): ``/api/public/<salon>/``.

Every answer is built field by field from plain serializers, so a field added for the staff cannot
reach the page. Staff logins are ignored; the business comes only from the address.
"""

import datetime as dt
from pathlib import PurePath
from typing import Any

from django.conf import settings
from django.http import FileResponse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.models import Tenant
from messaging.templates import messaging_settings
from scheduling.opening import opening_hours
from services.models import Service
from staff.models import StaffMember

from .models import OnlineBookingSettings
from .offer import online_people, online_services, people_by_service
from .times import OnlineTimes, booking_window

MAX_DAYS = 14
MAX_SERVICES = 10


class PublicView(APIView):
    """Finds the salon by its slug. An unknown, inactive or switched-off one is the same 404."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "online_page"

    online: OnlineBookingSettings
    salon: Tenant

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # The limit of requests comes first, so guessing addresses counts too.
        super().initial(request, *args, **kwargs)
        online = (
            OnlineBookingSettings.objects.select_related("tenant")
            .filter(is_enabled=True, tenant__is_active=True, tenant__slug=kwargs["salon"])
            .first()
        )
        if online is None:
            raise NotFound()
        self.online, self.salon = online, online.tenant


class OnlineHoursSerializer(serializers.Serializer[Any]):
    weekday = serializers.IntegerField(help_text="0 is Monday. Closed days are left out.")
    opens_at = serializers.TimeField()
    closes_at = serializers.TimeField()


class OnlineServiceSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    name = serializers.CharField()
    duration_minutes = serializers.IntegerField()
    price = serializers.DecimalField(max_digits=8, decimal_places=2)
    price_max = serializers.DecimalField(
        max_digits=8, decimal_places=2, allow_null=True, help_text="Set for a price range."
    )
    people = serializers.ListField(
        child=serializers.IntegerField(), help_text="Who does the service, by id."
    )


class OnlineCategorySerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    name = serializers.CharField()
    services = OnlineServiceSerializer(many=True)


class OnlinePersonSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    name = serializers.CharField(
        help_text="The first name; with the initial of the last name when two people share it."
    )
    photo_version = serializers.CharField(help_text="Empty when there is no photo.")


class OnlineSalonSerializer(serializers.Serializer[Any]):
    name = serializers.CharField()
    address = serializers.CharField(help_text="Empty when the salon gave none.")
    phone = serializers.CharField(help_text="Empty when the salon gave none.")
    review_link = serializers.CharField(help_text="An http(s) address or empty.")
    opening_hours = OnlineHoursSerializer(many=True)
    color = serializers.CharField(help_text="#RRGGBB.")
    logo_version = serializers.CharField(help_text="Empty when there is no logo.")
    welcome_text = serializers.CharField()
    terms = serializers.CharField()
    privacy_notice = serializers.CharField()
    cancel_limit_hours = serializers.IntegerField(
        help_text="How long before a visit it can still be cancelled online."
    )
    turnstile_site_key = serializers.CharField(
        help_text="For the check that a person asks for a code."
    )
    categories = OnlineCategorySerializer(many=True)
    people = OnlinePersonSerializer(many=True)


def web_link(link: str) -> str:
    """The salon types the link by hand, often without ``https://``. Never another scheme."""
    link = link.strip()
    if link.lower().startswith(("https://", "http://")):
        return link
    return f"https://{link}" if link and ":" not in link.split("/")[0] else ""


def public_names(people: list[StaffMember]) -> dict[int, str]:
    first_names = [person.first_name for person in people]
    return {
        person.pk: f"{person.first_name} {person.last_name[0]}."
        if person.last_name and first_names.count(person.first_name) > 1
        else person.first_name
        for person in people
    }


def categories(services: list[Service], people: dict[int, list[int]]) -> list[dict[str, Any]]:
    """The services in the order of the price list; one that nobody online does is left out."""
    found: dict[int, dict[str, Any]] = {}
    for service in services:
        if service.pk not in people:
            continue
        category = found.setdefault(
            service.category_id,
            {"id": service.category_id, "name": service.category.name, "services": []},
        )
        category["services"].append(
            {
                "id": service.pk,
                "name": service.name,
                "duration_minutes": service.duration_minutes,
                "price": service.price,
                "price_max": service.price_max,
                "people": people[service.pk],
            }
        )
    return list(found.values())


class OnlineSalonView(PublicView):
    @extend_schema(operation_id="online_salon_retrieve", responses=OnlineSalonSerializer)
    def get(self, request: Request, salon: str) -> Response:
        """The salon, its services and the people a client can choose."""
        online, contact = self.online, messaging_settings(self.salon)
        services = list(online_services(self.salon).select_related("category"))
        by_service = people_by_service(self.salon)
        busy_with = {pk for service in services for pk in by_service.get(service.pk, [])}
        people = [person for person in online_people(self.salon) if person.pk in busy_with]
        names = public_names(people)
        data = {
            "name": self.salon.name,
            "address": contact.salon_address,
            "phone": contact.salon_phone,
            "review_link": web_link(contact.review_link),
            "opening_hours": [day for day in opening_hours(self.salon) if not day.is_closed],
            "color": online.color,
            "logo_version": PurePath(online.logo.name or "").stem,
            "welcome_text": online.welcome_text,
            "terms": online.terms,
            "privacy_notice": online.privacy_notice,
            "cancel_limit_hours": online.cancel_limit_hours,
            "turnstile_site_key": settings.TURNSTILE_SITE_KEY,
            "categories": categories(services, by_service),
            "people": [
                {
                    "id": person.pk,
                    "name": names[person.pk],
                    "photo_version": person.photo_version,
                }
                for person in people
            ],
        }
        return Response(OnlineSalonSerializer(data).data)


class OnlineLogoView(PublicView):
    @extend_schema(
        operation_id="online_logo_retrieve",
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    def get(self, request: Request, salon: str) -> FileResponse:
        """This and the photos below are the only files that need no login (ADR 006)."""
        if not self.online.logo:
            raise NotFound()
        response = FileResponse(self.online.logo.open("rb"), content_type=self.online.logo_type)
        # The page asks with the version of the logo in the address.
        response["Cache-Control"] = "public, max-age=86400"
        return response


class OnlinePhotoView(PublicView):
    @extend_schema(
        operation_id="online_photo_retrieve",
        responses={(200, "image/jpeg"): OpenApiTypes.BINARY},
    )
    def get(self, request: Request, salon: str, person: int) -> FileResponse:
        """The photo of somebody who can be booked online; for anybody else a 404."""
        member = online_people(self.salon).filter(pk=person).first()
        if member is None or not member.photo:
            raise NotFound()
        response = FileResponse(member.photo.open("rb"), content_type="image/jpeg")
        # Not in shared caches, which would still give out a photo that was removed.
        response["Cache-Control"] = "private, max-age=3600"
        return response


def chosen_services(salon: Tenant, ids: list[int]) -> list[Service]:
    offered = {service.pk: service for service in online_services(salon)}
    # The same words for a service that is off, archived or of another business.
    if any(pk not in offered for pk in ids) or len(set(ids)) != len(ids):
        raise serializers.ValidationError({"services": [_("Choose the services again.")]})
    return [offered[pk] for pk in ids]


def chosen_people(salon: Tenant, services: list[Service], chosen: int | None) -> list[StaffMember]:
    """Everybody online who does all the services, or only the chosen person."""
    by_service = people_by_service(salon)
    people = [
        person
        for person in online_people(salon)
        if all(person.pk in by_service.get(service.pk, []) for service in services)
    ]
    if chosen is None:
        return people
    people = [person for person in people if person.pk == chosen]
    if not people:
        raise serializers.ValidationError({"person": [_("Choose another person.")]})
    return people


class OnlineTimesQuerySerializer(serializers.Serializer[Any]):
    services = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        max_length=MAX_SERVICES,
        help_text="In the order they are done.",
    )
    person = serializers.IntegerField(required=False, help_text="Without it: anyone.")
    date = serializers.DateField(
        required=False, help_text="The first day; moved into the days that can be booked."
    )
    days = serializers.IntegerField(min_value=1, max_value=MAX_DAYS, default=7)


class OnlineDaySerializer(serializers.Serializer[Any]):
    date = serializers.DateField()
    times = serializers.ListField(child=serializers.DateTimeField())


class OnlineFirstDaySerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    first_day = serializers.DateField(allow_null=True)


class OnlineTimesSerializer(serializers.Serializer[Any]):
    first_date = serializers.DateField(help_text="The first day that can be booked.")
    last_date = serializers.DateField(help_text="The last day that can be booked.")
    days = OnlineDaySerializer(many=True)
    people = OnlineFirstDaySerializer(
        many=True,
        help_text="For anyone: each person who does all the services, with her first free day. "
        "Empty when a person was asked for.",
    )


class OnlineTimesView(PublicView):
    @extend_schema(
        operation_id="online_times_retrieve",
        parameters=[OnlineTimesQuerySerializer],
        responses=OnlineTimesSerializer,
    )
    def get(self, request: Request, salon: str) -> Response:
        """Free hours for one or several services in a row, done by one person."""
        query = OnlineTimesQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        chosen = query.validated_data.get("person")
        services = chosen_services(self.salon, query.validated_data["services"])
        people = chosen_people(self.salon, services, chosen)

        window = booking_window(self.online)
        asked = query.validated_data.get("date") or window.first
        first = min(max(asked, window.first), window.last)
        days = min(query.validated_data["days"], (window.last - first).days + 1)
        dates = [first + dt.timedelta(days=number) for number in range(days)]
        read = (window.first, window.last) if chosen is None else (dates[0], dates[-1])
        times = OnlineTimes(self.salon, window, services, people, *read)
        data = {
            "first_date": window.first,
            "last_date": window.last,
            "days": [{"date": date, "times": times.on(date)} for date in dates],
            "people": [
                {"id": person.pk, "first_day": times.first_free_day(person)} for person in people
            ]
            if chosen is None
            else [],
        }
        response = Response(OnlineTimesSerializer(data).data)
        response["Cache-Control"] = "no-store"
        return response
