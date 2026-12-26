"""SMS i e-mail > Wiadomości: every message with its status, and the month's numbers."""

import datetime as dt
from decimal import ROUND_FLOOR, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings as django_settings
from django.db import transaction
from django.db.models import Count, DateTimeField, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _
from django_filters import rest_framework as filters
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import BookingItem
from clients.models import Client
from clients.text import phone_digits, search
from core.api import TenantScopedViewSetMixin
from core.permissions import current_membership
from core.tenancy import request_tenant
from online.phone_checks import daily_limit_reached

from .api import MESSAGING_PERMISSIONS, SMS_MODES
from .models import Channel, Message, MessageKind, MessageStatus
from .outbox import finish, send_message
from .providers import get_sms_provider
from .templates import messaging_settings
from .visits_api import VisitMessageSerializer

# The salon is told to top up SMSAPI below this many messages (DECISIONS.md "SMS / e-mail").
LOW_BALANCE_SMS = 100
WENT = (MessageStatus.SENT, MessageStatus.DELIVERED)


# When it went, or when it goes (or was due) for one that did not go.
MOMENT = Coalesce("sent_at", "due_at", output_field=DateTimeField())


def moment_from(start: dt.datetime) -> Q:
    return Q(sent_at__gte=start) | Q(sent_at__isnull=True, due_at__gte=start)


def moment_before(end: dt.datetime) -> Q:
    return Q(sent_at__lt=end) | Q(sent_at__isnull=True, due_at__lt=end)


def day_start(day: dt.date, zone: ZoneInfo) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(), tzinfo=zone)


def tenant_clients(request: Any) -> QuerySet[Client]:
    tenant = request_tenant(request)
    return Client.objects.none() if tenant is None else Client.objects.for_tenant(tenant)


# django-filter has no type hints.
class MessageFilter(filters.FilterSet):  # type: ignore[misc]
    date_from = filters.DateFilter(method="filter_date_from", label="From this day (salon time)")
    date_to = filters.DateFilter(method="filter_date_to", label="Until this day, inclusive")
    kind = filters.MultipleChoiceFilter(choices=MessageKind.choices)
    status = filters.MultipleChoiceFilter(choices=MessageStatus.choices)
    channel = filters.ChoiceFilter(choices=Channel.choices)
    client = filters.ModelChoiceFilter(queryset=tenant_clients)
    search = filters.CharFilter(
        method="filter_search",
        label="Words of the client's name or e-mail, or digits of her phone",
    )

    class Meta:
        model = Message
        fields: list[str] = []

    def zone(self) -> ZoneInfo:
        return ZoneInfo(current_membership(self.request).tenant.time_zone)

    def filter_date_from(self, queryset: QuerySet[Message], name: str, value: dt.date) -> Any:
        return queryset.filter(moment_from(day_start(value, self.zone())))

    def filter_date_to(self, queryset: QuerySet[Message], name: str, value: dt.date) -> Any:
        return queryset.filter(moment_before(day_start(value + dt.timedelta(days=1), self.zone())))

    def filter_search(self, queryset: QuerySet[Message], name: str, value: str) -> Any:
        found = Q(client__in=search(tenant_clients(self.request), value))
        if digits := phone_digits(value):
            # A code has no client, only the number it went to.
            found |= Q(client__isnull=True, recipient__contains=digits)
        return queryset.filter(found)


class LogClientSerializer(serializers.ModelSerializer[Client]):
    class Meta:
        model = Client
        fields = ["id", "first_name", "last_name"]
        read_only_fields = fields


class LogMessageSerializer(VisitMessageSerializer):
    """A row of the log, with the client and a link to the visit."""

    at = serializers.DateTimeField(read_only=True)
    visit_at = serializers.DateTimeField(
        read_only=True, allow_null=True, help_text="When the visit starts, for its link."
    )
    client = LogClientSerializer(read_only=True, allow_null=True, help_text="Empty for a code.")
    sent_by = serializers.SerializerMethodField()

    class Meta(VisitMessageSerializer.Meta):
        fields = [
            *VisitMessageSerializer.Meta.fields,
            "at",
            "client",
            "booking",
            "visit_at",
            "attempts",
            "consent_overridden",
            "sent_by",
        ]
        read_only_fields = fields

    def get_sent_by(self, message: Message) -> str:
        user = message.created_by
        return "" if user is None else user.get_full_name() or user.email


class MessagePagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class MessageViewSet(
    TenantScopedViewSetMixin[Message],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Message],
):
    """Every message in time order. A failed one can be sent again and a planned one cancelled."""

    queryset = Message.objects.select_related("client", "created_by")
    serializer_class = LogMessageSerializer
    permission_classes = MESSAGING_PERMISSIONS
    pagination_class = MessagePagination
    filter_backends = [filters.DjangoFilterBackend]
    filterset_class = MessageFilter

    def get_queryset(self) -> QuerySet[Message]:
        first_item = BookingItem.objects.filter(booking=OuterRef("booking")).order_by("starts_at")
        return (
            super()
            .get_queryset()
            .annotate(at=MOMENT, visit_at=Subquery(first_item.values("starts_at")[:1]))
            .order_by("at", "pk")
        )

    def locked(self, pk: Any) -> Message:
        return Message.objects.select_for_update().get(pk=self.get_object().pk)

    @extend_schema(request=None, responses=LogMessageSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        """Stops a planned message. One that is being sent or went cannot be stopped."""
        user = request.user
        with transaction.atomic():
            message = self.locked(pk)
            if message.status != MessageStatus.SCHEDULED:
                raise serializers.ValidationError(
                    {"detail": _("Only a planned message can be cancelled.")}
                )
            name = user.get_full_name() or user.email  # type: ignore[union-attr]
            finish(message, MessageStatus.CANCELLED, _("Cancelled by %(name)s.") % {"name": name})
        return Response(self.get_serializer(self.get_queryset().get(pk=message.pk)).data)

    @extend_schema(request=None, responses=LogMessageSerializer)
    @action(detail=True, methods=["post"])
    def resend(self, request: Request, pk: Any = None) -> Response:
        """Sends a failed message again, or a planned one now. It is checked again first: a
        phone fixed on the client card is used, and one for a cancelled visit does not go."""
        now = timezone.now()
        with transaction.atomic():
            message = self.locked(pk)
            if message.kind == MessageKind.PHONE_CODE:
                # The code is not kept, and its client asks for a new one on the page.
                raise serializers.ValidationError({"detail": _("A code cannot be sent again.")})
            if message.status not in (MessageStatus.FAILED, MessageStatus.SCHEDULED):
                raise serializers.ValidationError(
                    {"detail": _("Only a failed or planned message can be sent now.")}
                )
            message.status = MessageStatus.SENDING
            message.error = ""
            message.attempts = 0
            message.due_at = now
            message.save()
        send_message(message, get_sms_provider(), now)
        return Response(self.get_serializer(self.get_queryset().get(pk=message.pk)).data)


class MessagingSummarySerializer(serializers.Serializer[dict[str, Any]]):
    month = serializers.DateField(help_text="The first day of the month.")
    sms = serializers.IntegerField(help_text="SMS that went this month.")
    sms_parts = serializers.IntegerField()
    sms_cost = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Estimated from the price per part in the settings.",
    )
    emails = serializers.IntegerField(help_text="E-mails that went this month.")
    failed_today = serializers.IntegerField()
    booking_codes_used_up = serializers.BooleanField(
        help_text="Online booking sent its codes for today, so its page asks clients to call."
    )
    sms_mode = serializers.ChoiceField(
        choices=SMS_MODES,
        help_text="test: messages are only logged (console provider).",
    )
    balance = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        allow_null=True,
        help_text="SMSAPI points (PLN); null when SMSAPI did not answer.",
    )
    balance_sms = serializers.IntegerField(
        allow_null=True, help_text="About how many one-part SMS the balance pays for."
    )
    balance_low = serializers.BooleanField(help_text=f"Under {LOW_BALANCE_SMS} SMS.")


class MessagingSummaryView(APIView):
    """The cards above the log: this month's SMS and e-mails, the cost and the SMSAPI balance."""

    permission_classes = MESSAGING_PERMISSIONS

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "month",
                str,
                description="YYYY-MM; this month when left out.",
                required=False,
            )
        ],
        responses=MessagingSummarySerializer,
    )
    def get(self, request: Request) -> Response:
        tenant = current_membership(request).tenant
        zone = ZoneInfo(tenant.time_zone)
        today = timezone.localdate(timezone=zone)
        month = self.month(request.query_params.get("month"), today)
        start = day_start(month, zone)
        end = day_start((month + dt.timedelta(days=32)).replace(day=1), zone)
        went = Message.objects.for_tenant(tenant).filter(
            status__in=WENT, sent_at__gte=start, sent_at__lt=end
        )
        totals = went.aggregate(
            sms=Count("pk", filter=Q(channel=Channel.SMS)),
            # A message the provider did not count (e.g. the console) is one part.
            sms_parts=Coalesce(Sum(Coalesce("parts", 1), filter=Q(channel=Channel.SMS)), 0),
            emails=Count("pk", filter=Q(channel=Channel.EMAIL)),
        )
        failed_today = (
            Message.objects.for_tenant(tenant)
            .filter(moment_from(day_start(today, zone)))
            .filter(moment_before(day_start(today + dt.timedelta(days=1), zone)))
            .filter(status=MessageStatus.FAILED)
            .count()
        )
        settings = messaging_settings(tenant)
        balance = get_sms_provider().account(settings.sms_sender).balance
        price = settings.sms_part_price
        balance_sms = (
            int((balance / price).to_integral_value(ROUND_FLOOR))
            if balance is not None and price > 0
            else None
        )
        summary = {
            "month": month,
            **totals,
            "sms_cost": (totals["sms_parts"] * price).quantize(Decimal("0.01")),
            "failed_today": failed_today,
            "booking_codes_used_up": daily_limit_reached(tenant),
            "sms_mode": "smsapi" if django_settings.SMS_PROVIDER == "smsapi" else "test",
            "balance": balance,
            "balance_sms": balance_sms,
            "balance_low": balance_sms is not None and balance_sms < LOW_BALANCE_SMS,
        }
        return Response(MessagingSummarySerializer(summary).data)

    @staticmethod
    def month(value: str | None, today: dt.date) -> dt.date:
        if not value:
            return today.replace(day=1)
        try:
            return dt.datetime.strptime(value, "%Y-%m").date()
        except ValueError:
            raise serializers.ValidationError({"month": _("Give the month as YYYY-MM.")}) from None
