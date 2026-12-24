"""The list "Czas na wizytę" (RET-3): clients who should be back and have nothing booked."""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from django.core.paginator import Paginator
from django.db.models import TextChoices, prefetch_related_objects
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Client
from core.api import (
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm, Tenant
from core.permissions import HasPerm, current_membership
from finance.recurring import tenant_today
from messaging.returns import ReturnSms, ReturnSmsState, sms_states
from sales.models import Package
from sales.packages import active, package_state, with_counts
from staff.models import StaffMember

from .api import BookingClientSerializer, BookingPackageSerializer
from .models import ReturnDecision
from .returns import DueClient, DueService, due_clients, hide

PAGE_SIZE = 50
WEEK = dt.timedelta(days=7)


class DueState(TextChoices):
    ALL = "all", _("all")
    WEEK = "week", _("in the next 7 days")
    OVERDUE = "overdue", _("past the date")


def in_state(due: DueClient, state: str, today: dt.date) -> bool:
    if state == DueState.WEEK:
        return today <= due.day <= today + WEEK
    if state == DueState.OVERDUE:
        return due.day < today
    return True


class DueQuerySerializer(TenantScopedSerializer[None]):
    state = serializers.ChoiceField(choices=DueState.choices, default=DueState.ALL)
    staff_member = serializers.PrimaryKeyRelatedField(
        queryset=StaffMember.objects.all(),
        required=False,
        help_text="Clients who had one of the due services with this person.",
    )
    page = serializers.IntegerField(min_value=1, default=1)


@dataclass(frozen=True)
class DueRow:
    """A client of one page with what the list shows about her."""

    due: DueClient
    sms: ReturnSms
    # Karnety that can pay for a next treatment, by service.
    packages: dict[int, Package]


class DueServiceSerializer(serializers.Serializer[DueService]):
    service = serializers.IntegerField(source="item.service_id")
    service_name = serializers.CharField(source="item.service.name")
    staff_member = serializers.IntegerField(source="item.staff_member_id")
    booking = serializers.IntegerField(source="item.booking_id")
    visit_day = serializers.DateField()
    day = serializers.DateField(help_text="When she should be back for this service.")
    package = serializers.SerializerMethodField(
        help_text="Her karnet for this service, the one ending first."
    )

    @extend_schema_field(BookingPackageSerializer(allow_null=True))
    def get_package(self, due: DueService) -> Any:
        package = self.context["packages"].get(due.item.service_id)
        if package is None:
            return None
        left = package_state(package, dt.date.min).left
        shown = {"name": package.name, "treatments": package.treatments, "left": left}
        return BookingPackageSerializer(shown).data


class ReturnSmsSerializer(serializers.Serializer[ReturnSms]):
    state = serializers.ChoiceField(choices=ReturnSmsState.choices)
    at = serializers.DateTimeField(
        allow_null=True, help_text="When this SMS or the promotion went or will go."
    )


class DueClientSerializer(serializers.Serializer[DueRow]):
    client = BookingClientSerializer(source="due.client")
    day = serializers.DateField(source="due.day", help_text="The earliest date of her services.")
    services = serializers.SerializerMethodField(help_text="The earliest date first.")
    sms = ReturnSmsSerializer()

    @extend_schema_field(DueServiceSerializer(many=True))
    def get_services(self, row: DueRow) -> Any:
        services: Any = row.due.services
        return DueServiceSerializer(services, many=True, context={"packages": row.packages}).data


class DueCountsSerializer(serializers.Serializer[None]):
    all = serializers.IntegerField()
    week = serializers.IntegerField()
    overdue = serializers.IntegerField()


class DueClientsSerializer(serializers.Serializer[Any]):
    count = serializers.IntegerField(help_text="Clients in the chosen state, on every page.")
    page = serializers.IntegerField(help_text="The last page when a later one was asked for.")
    pages = serializers.IntegerField()
    counts = DueCountsSerializer(help_text="Clients in every state, for the same person.")
    results = DueClientSerializer(many=True)


def rows_of(tenant: Tenant, page: Collection[DueClient]) -> list[DueRow]:
    clients = [due.client for due in page]
    prefetch_related_objects(clients, "consents")
    states = sms_states(tenant, page, timezone.now())
    packages: dict[int, dict[int, Package]] = {}
    owned = with_counts(Package.objects.for_tenant(tenant).filter(client__in=clients))
    usable = active(owned, tenant_today(tenant)).order_by("valid_until", "pk")
    for package in usable.prefetch_related("services"):
        of_client = packages.setdefault(package.client_id, {})
        for service in package.services.all():
            of_client.setdefault(service.pk, package)
    return [DueRow(due, states[due.client.pk], packages.get(due.client.pk, {})) for due in page]


class DueClientsView(APIView):
    """Clients whose next visit is due and who have nothing booked, the earliest date first."""

    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_ALL_BOOKINGS)]

    @extend_schema(
        operation_id="returns_list",
        parameters=[DueQuerySerializer],
        responses=DueClientsSerializer,
    )
    def get(self, request: Request) -> Response:
        query = DueQuerySerializer(data=request.query_params, context={"request": request})
        query.is_valid(raise_exception=True)
        values = query.validated_data
        tenant = current_membership(request).tenant
        today = tenant_today(tenant)
        found = due_clients(tenant)
        if person := values.get("staff_member"):
            found = [
                due
                for due in found
                if any(service.item.staff_member_id == person.pk for service in due.services)
            ]
        counts = {
            state: sum(in_state(due, state, today) for due in found) for state in DueState.values
        }
        chosen = [due for due in found if in_state(due, values["state"], today)]
        # A client leaves the list once she is booked, so the last page may be gone.
        page = Paginator(chosen, PAGE_SIZE).get_page(values["page"])
        body = {
            "count": len(chosen),
            "page": page.number,
            "pages": page.paginator.num_pages,
            "counts": counts,
            "results": rows_of(tenant, list(page.object_list)),
        }
        return Response(DueClientsSerializer(body).data)


class ReturnDecisionSerializer(TenantScopedModelSerializer[ReturnDecision]):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all(), write_only=True)
    postpone = serializers.BooleanField(
        write_only=True,
        default=False,
        help_text="True: back on the list in 7 days; false: only after her next completed visit.",
    )

    class Meta:
        model = ReturnDecision
        fields = [
            "id",
            "client",
            "postpone",
            "reason",
            "booking",
            "hidden_until",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["booking", "hidden_until", "is_active", "created_at"]


class ReturnDecisionViewSet(
    TenantScopedViewSetMixin[ReturnDecision],
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ReturnDecision],
):
    """Hiding a client from the list, and taking it back."""

    queryset = ReturnDecision.objects.all()
    serializer_class = ReturnDecisionSerializer
    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_ALL_BOOKINGS)]

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        decision = hide(
            current_membership(request),
            values["client"],
            postpone=values["postpone"],
            reason=values.get("reason", ""),
        )
        return Response(self.get_serializer(decision).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=ReturnDecisionSerializer)
    @action(detail=True, methods=["post"])
    def undo(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        decision = self.get_object()
        if decision.is_active:
            decision.is_active = False
            decision.save()
        return Response(self.get_serializer(decision).data)
