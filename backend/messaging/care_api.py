"""SMS i e-mail > Zalecenia (CARE-1): ``manage_messaging``."""

from typing import Any

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.permissions import current_membership
from services.models import Service

from .api import MESSAGING_PERMISSIONS, RenderedSerializer, check_variables, rendered
from .care import (
    MAX_MESSAGES,
    add_to_reminder,
    approve,
    check_services,
    in_order,
    load_examples,
    save_messages,
)
from .models import (
    MAX_CARE_DAYS,
    MAX_CARE_HOURS,
    CareMessage,
    CareMoment,
    CareSet,
    Channel,
    MessageKind,
    MessagingSettings,
)
from .rendering import CARE_VARIABLES, longest_values, render, sample_values
from .sms_text import sms_text
from .templates import messaging_settings, template_for


class CareMessageSerializer(TenantScopedModelSerializer[CareMessage]):
    id = serializers.IntegerField(
        required=False, help_text="Without it the message is new. Left out ones are deleted."
    )
    days = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=MAX_CARE_DAYS,
        help_text="Only for the moment before.",
    )
    hours = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=0,
        max_value=MAX_CARE_HOURS,
        help_text="Only for the moment after; 0 is right after checkout.",
    )

    class Meta:
        model = CareMessage
        fields = ["id", "moment", "days", "hours", "sms_text", "email_subject", "email_text"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        # A PATCH of the set makes its messages partial too, but each comes as a whole.
        required = [_("This field is required.")]
        errors: dict[str, Any] = {
            name: required for name in ("moment", "sms_text", "email_text") if name not in attrs
        }
        if errors:
            raise serializers.ValidationError(errors)
        moment = attrs["moment"]
        needed = {CareMoment.BEFORE.value: "days", CareMoment.AFTER.value: "hours"}.get(moment)
        for name in ("days", "hours"):
            if name != needed:
                attrs[name] = None
            elif attrs.get(name) is None:
                errors[name] = [_("Enter a number.")]
        if moment == CareMoment.WITH_REMINDER:
            # The e-mail is the reminder, so it has the reminder's subject.
            attrs["email_subject"] = ""
        elif not attrs.get("email_subject"):
            errors["email_subject"] = [_("Enter the subject of the e-mail.")]
        for name in ("sms_text", "email_subject", "email_text"):
            try:
                check_variables(attrs.get(name, ""), allowed=CARE_VARIABLES)
            except serializers.ValidationError as error:
                errors[name] = error.detail
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class CareSetSerializer(TenantScopedModelSerializer[CareSet]):
    services = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Service.objects.all(),
        required=False,
        help_text="Saving sends the full list.",
    )
    messages = serializers.SerializerMethodField(help_text="In the order the client gets them.")
    approved_by = serializers.SerializerMethodField()

    class Meta:
        model = CareSet
        fields = [
            "id",
            "name",
            "services",
            "messages",
            "is_active",
            "is_example",
            "approved_at",
            "approved_by",
        ]
        read_only_fields = ["is_example", "approved_at"]

    @extend_schema_field(CareMessageSerializer(many=True))
    def get_messages(self, care_set: CareSet) -> list[dict[str, Any]]:
        messages = in_order(care_set.messages.all())
        return list(CareMessageSerializer(messages, many=True, context=self.context).data)

    def get_approved_by(self, care_set: CareSet) -> str | None:
        user = care_set.approved_by
        return (user.get_full_name() or user.email) if user else None

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = CareSet.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A set with this name already exists."))
        return name

    def validate_services(self, services: list[Service]) -> list[Service]:
        kept = set(self.instance.services.all()) if self.instance else set()
        gone = sorted(service.name for service in set(services) - kept if service.is_archived)
        if gone:
            raise serializers.ValidationError(
                _("%(name)s is archived.") % {"name": ", ".join(gone)}
            )
        return services


class CareSetWriteSerializer(CareSetSerializer):
    messages = CareMessageSerializer(  # type: ignore[assignment]
        many=True, required=False, help_text="Saving sends the full list."
    )

    def validate_messages(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(rows) > MAX_MESSAGES:
            raise serializers.ValidationError(
                _("A set has at most %(count)d messages.") % {"count": MAX_MESSAGES}
            )
        if sum(row["moment"] == CareMoment.WITH_REMINDER for row in rows) > 1:
            raise serializers.ValidationError(_("Only one text of a set can go with the reminder."))
        return rows


class CarePreviewInputSerializer(serializers.Serializer[None]):
    moment = serializers.ChoiceField(choices=CareMoment.choices)
    channel = serializers.ChoiceField(choices=Channel.choices)
    subject = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(allow_blank=True, trim_whitespace=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            check_variables(attrs["subject"], attrs["text"], allowed=CARE_VARIABLES)
        except serializers.ValidationError as error:
            raise serializers.ValidationError({"text": error.detail}) from None
        return attrs


class CareRenderedSerializer(RenderedSerializer):
    added = serializers.CharField(
        help_text="The part of the text that is the advice; the rest is the reminder."
    )


class CarePreviewSerializer(serializers.Serializer[dict[str, Any]]):
    sample = CareRenderedSerializer(help_text="The text for a sample visit.")
    longest = CareRenderedSerializer(
        help_text="The longest text in this salon: its longest names and services."
    )


def care_rendered(
    settings: MessagingSettings, given: dict[str, Any], values: dict[str, str]
) -> dict[str, Any]:
    channel, subject, text = given["channel"], given["subject"], given["text"]
    added = render(text, values)
    if channel == Channel.SMS:
        added = sms_text(added, settings.strip_diacritics)
    if given["moment"] == CareMoment.WITH_REMINDER:
        reminder = template_for(settings.tenant, MessageKind.REMINDER, channel)
        subject = reminder.subject
        text = add_to_reminder(reminder.text, [text] if text else [], channel)
    return {**rendered(settings, channel, subject, text, values), "added": added}


class CareSetViewSet(
    TenantScopedViewSetMixin[CareSet],
    HistoryViewSetMixin[CareSet],
    PartialUpdateMixin[CareSet],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[CareSet],
):
    """The salon's advice for its treatments, with the messages of every set."""

    queryset = CareSet.objects.select_related("approved_by").prefetch_related(
        "services", "messages"
    )
    serializer_class = CareSetSerializer
    permission_classes = MESSAGING_PERMISSIONS
    pagination_class = None

    def _shown(self, care_set: CareSet, status: int = 200) -> Response:
        fresh = self.get_queryset().get(pk=care_set.pk)
        return Response(self.get_serializer(fresh).data, status=status)

    @transaction.atomic
    def _save(self, request: Request, care_set: CareSet | None) -> CareSet:
        serializer = CareSetWriteSerializer(
            care_set,
            data=request.data,
            partial=care_set is not None,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        messages = serializer.validated_data.pop("messages", None)
        if "services" in serializer.validated_data:
            check_services(tenant, serializer.validated_data["services"], care_set)
        values: dict[str, Any] = {} if care_set else {"tenant": tenant}
        if care_set and serializer.validated_data.get("is_active") and not care_set.is_active:
            values["active_since"] = timezone.now()
        saved = serializer.save(**values)
        if messages is not None:
            save_messages(saved, messages)
        return saved

    @extend_schema(request=CareSetWriteSerializer, responses={201: CareSetSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._shown(self._save(request, None), status=201)

    @extend_schema(request=CareSetWriteSerializer, responses=CareSetSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._shown(self._save(request, self.get_object()))

    @extend_schema(request=None, responses=CareSetSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The content is checked: from now on the set's messages go to clients."""
        care_set = self.get_object()
        approve(care_set, current_membership(request).user)
        return self._shown(care_set)

    @extend_schema(request=None, responses=CareSetSerializer(many=True))
    @action(detail=False, methods=["post"], url_path="load-examples")
    def load_examples(self, request: Request) -> Response:
        """Adds the example sets that are missing, not approved, and returns all sets."""
        load_examples(current_membership(request).tenant)
        return Response(self.get_serializer(self.get_queryset(), many=True).data)

    @extend_schema(request=CarePreviewInputSerializer, responses=CarePreviewSerializer)
    @action(detail=False, methods=["post"])
    def preview(self, request: Request) -> Response:
        """A text as it is sent, with its length and cost. One that goes with the reminder is
        counted together with the salon's reminder. The texts need not be saved."""
        data = CarePreviewInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tenant = current_membership(request).tenant
        settings = messaging_settings(tenant)
        preview = {
            "sample": care_rendered(settings, data.validated_data, sample_values(tenant, settings)),
            "longest": care_rendered(
                settings, data.validated_data, longest_values(tenant, settings)
            ),
        }
        return Response(CarePreviewSerializer(preview).data)
