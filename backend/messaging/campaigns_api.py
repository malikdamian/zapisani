"""SMS i e-mail > Promocje (DECISIONS.md "SMS campaigns"): ``manage_messaging``."""

from decimal import Decimal
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.relations import PrimaryKeyRelatedField
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import BookingItem
from clients.models import Client, ClientTag
from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import TenantScopedModel
from core.permissions import current_membership
from core.tenancy import request_tenant
from services.models import Service, ServiceCategory
from staff.models import StaffMember

from .api import (
    MESSAGING_PERMISSIONS,
    SmsCountSerializer,
    TestMessageSerializer,
    check_variables,
    checked_phone,
    sms_count_data,
)
from .campaign_results import messages_with_visits, with_results
from .campaign_sending import CampaignChanged, confirm_campaign, send_test, stop_campaign
from .campaigns import (
    Audience,
    CampaignPlan,
    CampaignSms,
    LastVisit,
    LeftOut,
    PlannedClient,
    audience_of,
    plan_campaign,
)
from .log_api import LogClientSerializer, MessagePagination
from .models import (
    AudienceMode,
    Campaign,
    CampaignStatus,
    Message,
    MessagingSettings,
)
from .rendering import CAMPAIGN_VARIABLES
from .templates import messaging_settings


class TenantIdsField(serializers.ListField):
    """Ids of the salon's records, checked with one query however many there are."""

    def __init__(self, *, model: type[TenantScopedModel], **kwargs: Any) -> None:
        self.model = model
        super().__init__(child=serializers.IntegerField(), **kwargs)

    def to_internal_value(self, data: Any) -> list[int]:
        ids = list(dict.fromkeys(super().to_internal_value(data)))
        tenant = request_tenant(self.context.get("request"))
        assert tenant is not None
        known = set(
            self.model.objects.for_tenant(tenant).filter(pk__in=ids).values_list("pk", flat=True)
        )
        for pk in ids:
            if pk not in known:
                message = PrimaryKeyRelatedField.default_error_messages["does_not_exist"]
                raise serializers.ValidationError(message.format(pk_value=pk))
        return ids

    def to_representation(self, data: Any) -> list[int]:
        # A many-to-many relation, or the ids kept in the filters.
        return [item.pk for item in data.all()] if hasattr(data, "all") else list(data)


class AudienceSerializer(serializers.Serializer[dict[str, Any]]):
    """The filters; a client has to fit all of them."""

    last_visit = serializers.ChoiceField(choices=LastVisit.choices, default=LastVisit.ANY)
    last_visit_days = serializers.IntegerField(min_value=1, max_value=3650, default=60)
    services = TenantIdsField(
        model=Service,
        default=list,
        help_text="Had one of these services, or one of the categories, in Zapisani.",
    )
    categories = TenantIdsField(model=ServiceCategory, default=list)
    staff_members = TenantIdsField(
        model=StaffMember, default=list, help_text="Was served by one of them in Zapisani."
    )
    tags = TenantIdsField(model=ClientTag, default=list, help_text="Has any of them.")
    no_upcoming_visit = serializers.BooleanField(default=False)


@extend_schema_field(AudienceSerializer)
class AudienceField(serializers.Field[dict[str, Any], Any, dict[str, Any], Any]):
    """The filters are saved as a whole: what a request leaves out gets its default."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        filters = AudienceSerializer(data=data, context=self.context)
        filters.is_valid(raise_exception=True)
        return dict(filters.validated_data)

    def to_representation(self, value: Any) -> dict[str, Any]:
        return dict(AudienceSerializer(value).data)


class CampaignResultsSerializer(serializers.Serializer[Any]):
    """Read from the annotations of ``with_results``."""

    recipients = serializers.IntegerField(source="recipients_number")
    waiting = serializers.IntegerField(source="waiting_number", help_text="Not sent yet.")
    sent = serializers.IntegerField(source="sent_number", help_text="Went, delivered or not yet.")
    delivered = serializers.IntegerField(source="delivered_number")
    failed = serializers.IntegerField(source="failed_number")
    skipped = serializers.IntegerField(
        source="skipped_number", help_text="E.g. the consent was withdrawn before sending."
    )
    cancelled = serializers.IntegerField(source="cancelled_number")
    booked = serializers.IntegerField(
        source="booked_number",
        help_text="Clients with a visit written down within 14 days after the SMS, not cancelled.",
    )
    parts = serializers.IntegerField(source="sent_parts", help_text="SMS parts that went.")
    cost = serializers.SerializerMethodField()
    estimated_cost = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DecimalField(max_digits=12, decimal_places=2))
    def get_cost(self, campaign: Any) -> str:
        return str(campaign.real_cost.quantize(Decimal("0.01")))

    @extend_schema_field(serializers.DecimalField(max_digits=12, decimal_places=2))
    def get_estimated_cost(self, campaign: Any) -> str:
        """Of all recipients, as it was shown before confirming."""
        cost = (campaign.estimated_parts or 0) * (campaign.sms_price or Decimal(0))
        return str(cost.quantize(Decimal("0.01")))


class CampaignSerializer(TenantScopedModelSerializer[Campaign]):
    audience = AudienceField(required=False)
    picked_clients = TenantIdsField(model=Client, required=False)
    excluded_clients = TenantIdsField(
        model=Client, required=False, help_text="Left out by hand; only for the filters."
    )
    confirmed_by_name = serializers.SerializerMethodField()
    results = serializers.SerializerMethodField(help_text="Empty for a draft.")

    class Meta:
        model = Campaign
        fields = [
            "id",
            "name",
            "text",
            "audience_mode",
            "audience",
            "picked_clients",
            "excluded_clients",
            "send_at",
            "status",
            "confirmed_by_name",
            "confirmed_at",
            "estimated_parts",
            "results",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "status",
            "confirmed_at",
            "estimated_parts",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "text": {"help_text": "Without the line about resigning, which the app adds."},
            "send_at": {"help_text": "Empty: right after confirming."},
        }

    def get_confirmed_by_name(self, campaign: Campaign) -> str:
        user = campaign.confirmed_by
        return "" if user is None else user.get_full_name() or user.email

    @extend_schema_field(CampaignResultsSerializer(allow_null=True))
    def get_results(self, campaign: Campaign) -> dict[str, Any] | None:
        if campaign.status == CampaignStatus.DRAFT:
            return None
        return dict(CampaignResultsSerializer(campaign).data)

    def validate_text(self, value: str) -> str:
        check_variables(value, allowed=CAMPAIGN_VARIABLES)
        return value


class CampaignPreviewInputSerializer(serializers.Serializer[None]):
    text = serializers.CharField(allow_blank=True, trim_whitespace=False)
    audience_mode = serializers.ChoiceField(choices=AudienceMode.choices)
    audience = AudienceField(default=dict)
    picked_clients = TenantIdsField(model=Client, default=list)
    excluded_clients = TenantIdsField(model=Client, default=list)
    send_at = serializers.DateTimeField(allow_null=True, default=None)

    def validate_text(self, value: str) -> str:
        check_variables(value, allowed=CAMPAIGN_VARIABLES)
        return value


class LeftOutSerializer(serializers.Serializer[dict[str, Any]]):
    reason = serializers.ChoiceField(choices=LeftOut.choices)
    count = serializers.IntegerField()


class CampaignSmsSerializer(serializers.Serializer[dict[str, Any]]):
    first_name = serializers.CharField()
    text = serializers.CharField(help_text="As it is sent, with the line about resigning.")
    sms = SmsCountSerializer()


class CampaignPreviewSerializer(serializers.Serializer[dict[str, Any]]):
    matching = serializers.IntegerField(help_text="Receiving plus everyone left out.")
    receiving = serializers.IntegerField()
    left_out = LeftOutSerializer(many=True, help_text="Every client has one reason.")
    recent_campaign = serializers.IntegerField(
        help_text="Chosen clients who get the SMS although they had a promotion recently."
    )
    parts = serializers.IntegerField(help_text="SMS parts of all recipients together.")
    cost = serializers.DecimalField(max_digits=10, decimal_places=2)
    sample = CampaignSmsSerializer(
        help_text="The SMS of the first recipient; of a made-up client when there is none."
    )
    longest = CampaignSmsSerializer(help_text="The longest SMS among the recipients.")
    empty_variables = serializers.ListField(
        child=serializers.CharField(),
        help_text="Salon data missing in the settings: the campaign cannot go without it.",
    )


class CampaignRecipientSerializer(serializers.Serializer[PlannedClient]):
    id = serializers.IntegerField(source="client.pk")
    first_name = serializers.CharField(source="client.first_name")
    last_name = serializers.CharField(source="client.last_name")
    phone = serializers.CharField(source="client.phone")
    last_visit_at = serializers.DateTimeField(source="client.last_visit_at", allow_null=True)
    reason = serializers.ChoiceField(
        choices=LeftOut.choices, allow_null=True, help_text="Empty: she gets the SMS."
    )
    recent_campaign_at = serializers.DateTimeField(
        allow_null=True, help_text="Another promotion within the limit of days."
    )


class BookedVisitSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField()
    starts_at = serializers.DateTimeField()
    services = serializers.ListField(child=serializers.CharField())


class CampaignMessageSerializer(serializers.ModelSerializer[Message]):
    client = LogClientSerializer(read_only=True)
    visit = serializers.SerializerMethodField(
        help_text="The first visit written down within 14 days after the SMS, not cancelled."
    )

    class Meta:
        model = Message
        fields = ["id", "client", "recipient", "status", "error", "text", "visit"]
        read_only_fields = fields

    @extend_schema_field(BookedVisitSerializer(allow_null=True))
    def get_visit(self, message: Message) -> dict[str, Any] | None:
        visits: dict[int, dict[str, Any]] = self.context["visits"]
        visit = visits.get(getattr(message, "booked_visit", None) or 0)
        return None if visit is None else dict(BookedVisitSerializer(visit).data)


def booked_visits(messages: list[Message]) -> dict[int, dict[str, Any]]:
    """The visits made after these messages: when each starts and its services."""
    visits: dict[int, dict[str, Any]] = {}
    items = BookingItem.objects.filter(
        booking__in={getattr(message, "booked_visit", None) for message in messages} - {None}
    )
    for item in items.select_related("service").order_by("starts_at", "pk"):
        visit = visits.setdefault(
            item.booking_id, {"id": item.booking_id, "starts_at": item.starts_at, "services": []}
        )
        visit["services"].append(item.service.name)
    return visits


class ConfirmSerializer(serializers.Serializer[None]):
    recipients = serializers.IntegerField(
        min_value=0, help_text="How many clients the person saw; 409 when it changed meanwhile."
    )


class CampaignTestSerializer(serializers.Serializer[None]):
    phone = serializers.CharField()

    def validate_phone(self, value: str) -> str:
        return checked_phone(value)


def preview_data(plan: CampaignPlan, settings: MessagingSettings) -> dict[str, Any]:
    def sms(example: CampaignSms) -> dict[str, Any]:
        return {
            "first_name": example.first_name,
            "text": example.text,
            "sms": sms_count_data(example.count, settings),
        }

    receiving = plan.receiving
    return {
        "matching": len(plan.clients),
        "receiving": len(receiving),
        "left_out": [{"reason": reason, "count": count} for reason, count in plan.left_out.items()],
        "recent_campaign": sum(planned.recent_campaign_at is not None for planned in receiving),
        "parts": plan.parts,
        "cost": plan.parts * settings.sms_part_price,
        "sample": sms(plan.sample),
        "longest": sms(plan.longest),
        "empty_variables": plan.empty_variables,
    }


class CampaignViewSet(
    TenantScopedViewSetMixin[Campaign],
    HistoryViewSetMixin[Campaign],
    PartialUpdateMixin[Campaign],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[Campaign],
):
    """SMS campaigns, newest first. Only a draft can be changed or deleted."""

    queryset = Campaign.objects.select_related("confirmed_by").prefetch_related(
        "picked_clients", "excluded_clients"
    )
    serializer_class = CampaignSerializer
    permission_classes = MESSAGING_PERMISSIONS
    pagination_class = None

    def get_queryset(self) -> QuerySet[Campaign]:
        # Counting groups the rows, and Django then leaves out the default order.
        return with_results(super().get_queryset()).order_by("-created_at", "-pk")

    def get_object(self) -> Campaign:
        campaign = super().get_object()
        changes = self.action in ("partial_update", "destroy", "recipients")
        if changes and campaign.status != CampaignStatus.DRAFT:
            raise serializers.ValidationError({"detail": _("This promotion is no longer a draft.")})
        return campaign

    def perform_update(self, serializer: serializers.BaseSerializer[Campaign]) -> None:
        campaign = serializer.save()
        # The clients prefetched before the change are out of date.
        getattr(campaign, "_prefetched_objects_cache", {}).clear()

    @extend_schema(
        request=CampaignPreviewInputSerializer, responses=CampaignPreviewSerializer, filters=False
    )
    @action(detail=False, methods=["post"])
    def preview(self, request: Request) -> Response:
        """Who would get the SMS, why others would not, and the price. Nothing is saved."""
        data = CampaignPreviewInputSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        data.is_valid(raise_exception=True)
        given = data.validated_data
        tenant = current_membership(request).tenant
        audience = Audience(
            mode=given["audience_mode"],
            filters=given["audience"],
            picked=given["picked_clients"],
            excluded=given["excluded_clients"],
        )
        plan = plan_campaign(tenant, audience, given["text"], given["send_at"])
        preview = preview_data(plan, messaging_settings(tenant))
        return Response(CampaignPreviewSerializer(preview).data)

    @extend_schema(
        request=ConfirmSerializer,
        responses={200: CampaignSerializer, 409: CampaignPreviewSerializer},
    )
    @action(detail=True, methods=["post"])
    def confirm(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Creates one message per client, which the outbox sends. 409 with the new numbers when
        the recipients are not as many as the person saw."""
        campaign = self.get_object()
        data = ConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = current_membership(request)
        try:
            confirm_campaign(campaign, membership.user, data.validated_data["recipients"])
        except CampaignChanged as changed:
            preview = preview_data(changed.plan, messaging_settings(membership.tenant))
            return Response(
                CampaignPreviewSerializer(preview).data, status=status.HTTP_409_CONFLICT
            )
        return self.current(campaign)

    @extend_schema(request=None, responses=CampaignSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Cancels the messages that have not gone yet; the sent ones stay."""
        campaign = self.get_object()
        stop_campaign(campaign, current_membership(request).user)
        return self.current(campaign)

    @extend_schema(request=CampaignTestSerializer, responses=TestMessageSerializer)
    @action(detail=True, methods=["post"])
    def test(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Sends the text to one number, now, marked as a test. It is not in the results."""
        campaign = self.get_object()
        data = CampaignTestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        phone = data.validated_data["phone"]
        sent = {"to": phone, "text": send_test(campaign, phone)}
        return Response(TestMessageSerializer(sent).data)

    @extend_schema(
        responses=CampaignMessageSerializer(many=True),
        filters=False,
        parameters=[
            OpenApiParameter(
                "show",
                str,
                enum=["booked", "failed"],
                description="Only clients with a visit made after the SMS, or whose SMS failed.",
            )
        ],
    )
    @action(detail=True, methods=["get"], pagination_class=MessagePagination)
    def messages(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """What happened to the SMS of each client of a confirmed campaign, by name."""
        messages: Any = messages_with_visits(self.get_object(), request.query_params.get("show"))
        page: list[Any] = self.paginate_queryset(messages) or []
        context = {**self.get_serializer_context(), "visits": booked_visits(page)}
        rows = CampaignMessageSerializer(page, many=True, context=context)
        return self.get_paginated_response(rows.data)

    def current(self, campaign: Campaign) -> Response:
        """The campaign as it is after the change."""
        return Response(self.get_serializer(self.get_queryset().get(pk=campaign.pk)).data)

    @extend_schema(responses=CampaignRecipientSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], pagination_class=MessagePagination)
    def recipients(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The clients a draft is for, by name, each with the reason when she is left out."""
        campaign = self.get_object()
        plan = plan_campaign(
            campaign.tenant, audience_of(campaign), campaign.text, campaign.send_at
        )
        page = self.paginate_queryset(plan.clients) or []
        rows = [CampaignRecipientSerializer(planned).data for planned in page]
        return self.get_paginated_response(rows)
