"""Usługi > Wzory kart and the common part in Ustawienia (TRT-1). Consent forms and record
templates are changed with ``manage_services``, the common part and the settings with
``manage_settings``; whoever has one of them reads everything."""

from typing import Any

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils.translation import gettext as _
from drf_spectacular.utils import (
    PolymorphicProxySerializer,
    extend_schema,
    extend_schema_field,
)
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Membership, Perm, User
from core.permissions import current_membership
from core.tenancy import request_membership
from services.models import Service

from .blocks import AdviceTime, BlockType, FieldValue, Flag, Signer
from .models import FormKind, FormTemplate, FormVersion, TreatmentSettings
from .templates import (
    check_services,
    current_version,
    draft_of,
    load_examples,
    publish,
    salon_values,
    save_draft,
    treatment_settings,
)


def _reads_forms(membership: Membership | None) -> bool:
    return membership is not None and (
        membership.has_perm(Perm.MANAGE_SERVICES) or membership.has_perm(Perm.MANAGE_SETTINGS)
    )


def _changes_kind(membership: Membership, kind: str) -> bool:
    return membership.has_perm(
        Perm.MANAGE_SETTINGS if kind == FormKind.COMMON else Perm.MANAGE_SERVICES
    )


class TemplatePermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return _reads_forms(request_membership(request))

    def has_object_permission(self, request: Request, view: APIView, obj: FormTemplate) -> bool:
        return request.method in SAFE_METHODS or _changes_kind(
            current_membership(request), obj.kind
        )


class TreatmentSettingsPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = request_membership(request)
        if request.method in SAFE_METHODS:
            return _reads_forms(membership)
        return membership is not None and membership.has_perm(Perm.MANAGE_SETTINGS)


# --- Blocks: only for the API schema, ``blocks.clean_blocks`` checks them ------------------------


class TextBlockSerializer(serializers.Serializer[None]):
    type = serializers.ChoiceField(choices=[(BlockType.TEXT.value, "Text")])
    id = serializers.CharField(help_text="Stays the same in the next version.")
    title = serializers.CharField(allow_null=True)
    text = serializers.CharField()


class QuestionBlockSerializer(serializers.Serializer[None]):
    type = serializers.ChoiceField(choices=[(BlockType.QUESTION.value, "Question")])
    id = serializers.CharField(
        help_text="The same identifier in two forms means the same question, asked once."
    )
    text = serializers.CharField()
    details = serializers.CharField(allow_null=True, help_text='Asked after the answer "yes".')
    flag = serializers.ChoiceField(
        choices=Flag.choices, allow_null=True, help_text="The answer that needs attention."
    )


class AdviceBlockSerializer(serializers.Serializer[None]):
    type = serializers.ChoiceField(choices=[(BlockType.ADVICE.value, "Advice")])
    id = serializers.CharField()
    when = serializers.ChoiceField(choices=AdviceTime.choices)
    items = serializers.ListField(child=serializers.CharField())


class StatementBlockSerializer(serializers.Serializer[None]):
    type = serializers.ChoiceField(choices=[(BlockType.STATEMENT.value, "Statement")])
    id = serializers.CharField()
    text = serializers.CharField()
    required = serializers.BooleanField()  # type: ignore[assignment]
    signer = serializers.ChoiceField(choices=Signer.choices)


class FieldBlockSerializer(serializers.Serializer[None]):
    type = serializers.ChoiceField(choices=[(BlockType.FIELD.value, "Field")])
    id = serializers.CharField()
    # DRF moves declared fields off the class, so this does not replace Field.label.
    label = serializers.CharField()  # type: ignore[assignment]
    value = serializers.ChoiceField(choices=FieldValue.choices)
    unit = serializers.CharField(allow_null=True)
    choices = serializers.ListField(child=serializers.CharField())
    required = serializers.BooleanField()  # type: ignore[assignment]
    match = serializers.BooleanField(
        help_text="Tells records of the same template apart, e.g. the body area."
    )


BLOCKS = PolymorphicProxySerializer(
    component_name="FormBlock",
    serializers={
        BlockType.TEXT.value: TextBlockSerializer,
        BlockType.QUESTION.value: QuestionBlockSerializer,
        BlockType.ADVICE.value: AdviceBlockSerializer,
        BlockType.STATEMENT.value: StatementBlockSerializer,
        BlockType.FIELD.value: FieldBlockSerializer,
    },
    resource_type_field_name="type",
    many=True,
)


@extend_schema_field(BLOCKS)
class BlocksField(serializers.JSONField):
    pass


# --- Templates -----------------------------------------------------------------------------------


class FormVersionSerializer(TenantScopedModelSerializer[FormVersion]):
    blocks = BlocksField(read_only=True)
    published_by = serializers.SerializerMethodField()

    class Meta:
        model = FormVersion
        fields = ["id", "number", "blocks", "published_at", "published_by", "updated_at"]
        read_only_fields = fields

    def get_published_by(self, version: FormVersion) -> str | None:
        user: User | None = version.published_by
        return (user.get_full_name() or user.email) if user else None


class FormTemplateSerializer(TenantScopedModelSerializer[FormTemplate]):
    services = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Service.objects.all(),
        required=False,
        help_text="Saving sends the full list. The common part has none.",
    )
    blocks = BlocksField(
        write_only=True, required=False, help_text="Saved as the draft of the next version."
    )
    current = serializers.SerializerMethodField(help_text="The version in use, if there is one.")
    draft = serializers.SerializerMethodField(help_text="Changes that nobody approved yet.")

    class Meta:
        model = FormTemplate
        fields = [
            "id",
            "kind",
            "name",
            "services",
            "is_example",
            "is_archived",
            "blocks",
            "current",
            "draft",
        ]
        read_only_fields = ["is_example"]

    @extend_schema_field(FormVersionSerializer(allow_null=True))
    def get_current(self, template: FormTemplate) -> dict[str, Any] | None:
        version = current_version(template)
        return dict(FormVersionSerializer(version, context=self.context).data) if version else None

    @extend_schema_field(FormVersionSerializer(allow_null=True))
    def get_draft(self, template: FormTemplate) -> dict[str, Any] | None:
        version = draft_of(template)
        return dict(FormVersionSerializer(version, context=self.context).data) if version else None

    def validate_kind(self, kind: str) -> str:
        if self.instance is not None and kind != self.instance.kind:
            raise serializers.ValidationError(_("The kind of a form cannot be changed."))
        return kind

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        template = self.instance
        membership = current_membership(self.context["request"])
        kind = attrs.get("kind", template.kind if template else "")
        if not _changes_kind(membership, kind):
            raise PermissionDenied
        archived = attrs.get("is_archived", template.is_archived if template else False)
        if kind == FormKind.COMMON:
            self._check_common(attrs, archived)
        elif not archived:
            self._check_name(attrs.get("name", template.name if template else ""), kind)
        kept = set(template.services.all()) if template else set()
        gone = sorted(
            service.name for service in set(attrs.get("services", ())) - kept if service.is_archived
        )
        if gone:
            raise serializers.ValidationError(
                {"services": _("%(name)s is archived.") % {"name": ", ".join(gone)}}
            )
        return attrs

    def _check_common(self, attrs: dict[str, Any], archived: bool) -> None:
        if attrs.get("services"):
            raise serializers.ValidationError(
                {"services": _("The common part belongs to every form.")}
            )
        if archived:
            raise serializers.ValidationError(
                {"is_archived": _("The common part cannot be archived.")}
            )
        tenant = current_membership(self.context["request"]).tenant
        if (
            self.instance is None
            and FormTemplate.objects.for_tenant(tenant).filter(kind=FormKind.COMMON).exists()
        ):
            raise serializers.ValidationError({"kind": _("There is already a common part.")})

    def _check_name(self, name: str, kind: str) -> None:
        tenant = current_membership(self.context["request"]).tenant
        same_name = FormTemplate.objects.for_tenant(tenant).filter(
            kind=kind, is_archived=False, name__iexact=name
        )
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError({"name": _("A form with this name already exists.")})


class FormTemplateViewSet(
    TenantScopedViewSetMixin[FormTemplate],
    HistoryViewSetMixin[FormTemplate],
    PartialUpdateMixin[FormTemplate],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[FormTemplate],
):
    """Forms of every kind, archived ones too, each with the version in use and the draft."""

    queryset = FormTemplate.objects.prefetch_related("services", "versions__published_by")
    serializer_class = FormTemplateSerializer
    permission_classes = [IsAuthenticated, TemplatePermission]

    def perform_create(self, serializer: BaseSerializer[FormTemplate]) -> None:
        self._save(serializer, tenant=current_membership(self.request).tenant)

    def perform_update(self, serializer: BaseSerializer[FormTemplate]) -> None:
        self._save(serializer)

    @transaction.atomic
    def _save(self, serializer: BaseSerializer[FormTemplate], **values: Any) -> None:
        new = serializer.instance is None
        blocks = serializer.validated_data.pop("blocks", [] if new else None)
        template = serializer.save(**values)
        if not template.is_archived:
            check_services(template.tenant, template.kind, template.services.all(), template)
        if blocks is not None:
            try:
                save_draft(template, blocks)
            except serializers.ValidationError as error:
                raise serializers.ValidationError({"blocks": error.detail}) from None
        serializer.instance = self.get_queryset().get(pk=template.pk)

    def _shown(self, template: FormTemplate) -> Response:
        return Response(self.get_serializer(self.get_queryset().get(pk=template.pk)).data)

    @extend_schema(request=None, responses=FormTemplateSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Approves the draft: it becomes the next version, used from now on."""
        template = self.get_object()
        publish(template, current_membership(request).user)
        return self._shown(template)

    @extend_schema(request=None, responses=FormTemplateSerializer(many=True))
    @action(detail=False, methods=["post"], url_path="load-examples")
    def load_examples(self, request: Request) -> Response:
        """Adds the example forms that are missing, as drafts, and returns all forms."""
        membership = current_membership(request)
        if not membership.has_perm(Perm.MANAGE_SERVICES):
            raise PermissionDenied
        load_examples(membership.tenant)
        return Response(self.get_serializer(self.get_queryset(), many=True).data)


# --- Settings ------------------------------------------------------------------------------------


class PlaceholdersSerializer(serializers.Serializer[None]):
    salon = serializers.CharField()
    adres_salonu = serializers.CharField(help_text="Empty when the settings have none.")
    telefon_salonu = serializers.CharField(help_text="Empty when the settings have none.")
    okres_przechowywania = serializers.CharField()


class TreatmentSettingsSerializer(TenantScopedModelSerializer[TreatmentSettings]):
    placeholders = serializers.SerializerMethodField(
        help_text="What the placeholders of a form stand for; {zabieg} depends on the visit."
    )
    signing_pin = serializers.RegexField(
        r"^[0-9]{4,6}$",
        write_only=True,
        required=False,
        allow_blank=True,
        help_text="4 to 6 digits; empty turns the PIN off, then only a password unlocks.",
    )
    has_signing_pin = serializers.SerializerMethodField()

    class Meta:
        model = TreatmentSettings
        fields = ["retention_years", "placeholders", "signing_pin", "has_signing_pin"]

    def get_has_signing_pin(self, settings: TreatmentSettings) -> bool:
        return bool(settings.signing_pin)

    def validate_signing_pin(self, pin: str) -> str:
        return make_password(pin) if pin else ""

    @extend_schema_field(PlaceholdersSerializer)
    def get_placeholders(self, settings: TreatmentSettings) -> dict[str, str]:
        return salon_values(settings.tenant)


class TreatmentSettingsViewSet(
    TenantScopedViewSetMixin[TreatmentSettings], viewsets.GenericViewSet[TreatmentSettings]
):
    """``treatments/settings/`` without an id, one per business."""

    queryset = TreatmentSettings.objects.all()
    serializer_class = TreatmentSettingsSerializer
    permission_classes = [IsAuthenticated, TreatmentSettingsPermission]

    def get_object(self) -> TreatmentSettings:
        return treatment_settings(current_membership(self.request).tenant)

    @extend_schema(
        operation_id="treatment_settings_retrieve", responses=TreatmentSettingsSerializer
    )
    def show(self, request: Request) -> Response:
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(
        operation_id="treatment_settings_partial_update",
        request=TreatmentSettingsSerializer,
        responses=TreatmentSettingsSerializer,
    )
    def change(self, request: Request) -> Response:
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
