"""Signed forms with the answers, for whoever has ``treatment_records`` (TRT-3)."""

from typing import Any

from django.db.models import Q, QuerySet
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import Booking
from bookings.visits import visible_visits
from core.api import HistoryViewSetMixin, TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Perm, User
from core.permissions import HasPerm, current_membership

from .access import log_access
from .models import AccessKind, SignedForm, TreatmentDecision
from .signed_form_pdf import stored_pdf
from .signed_forms import Answer, decide, void_form
from .templates_api import BLOCKS


class GivenAnswerSerializer(serializers.Serializer[None]):
    answer = serializers.ChoiceField(choices=Answer.choices)
    details = serializers.CharField(allow_blank=True)


class FrozenClientSerializer(serializers.Serializer[None]):
    name = serializers.CharField()
    birth_date = serializers.DateField(allow_null=True)
    said_adult = serializers.BooleanField(
        allow_null=True, help_text="Her answer when the card had no full birth date."
    )


class FrozenTemplateSerializer(serializers.Serializer[None]):
    name = serializers.CharField()
    version = serializers.IntegerField()


@extend_schema_field(BLOCKS)
class FrozenBlocksField(serializers.JSONField):
    pass


class FrozenContentSerializer(serializers.Serializer[None]):
    client = FrozenClientSerializer()
    salon = serializers.CharField()
    form = FrozenTemplateSerializer()
    treatments = serializers.ListField(child=serializers.CharField())
    common = FrozenBlocksField()
    blocks = FrozenBlocksField()
    answers = serializers.DictField(
        child=GivenAnswerSerializer(), help_text="By the identifier of the question."
    )
    ticked = serializers.ListField(child=serializers.CharField())


def _name(user: User | None) -> str | None:
    return (user.get_full_name() or user.email) if user else None


class SignedFormSerializer(TenantScopedModelSerializer[SignedForm]):
    content = FrozenContentSerializer(read_only=True)
    flags = serializers.ListField(child=serializers.CharField(), read_only=True)
    needs_check = serializers.BooleanField(read_only=True)
    handed_over_by = serializers.SerializerMethodField()
    decided_by = serializers.SerializerMethodField()
    voided_by = serializers.SerializerMethodField()

    class Meta:
        model = SignedForm
        fields = [
            "id",
            "booking",
            "content",
            "flags",
            "needs_check",
            "is_minor",
            "guardian_name",
            "guardian_role",
            "content_hash",
            "signed_on",
            "signed_at",
            "handed_over_by",
            "previous",
            "decision",
            "decision_note",
            "decided_by",
            "decided_at",
            "voided_at",
            "voided_by",
            "void_reason",
            "sealed_until",
        ]
        read_only_fields = fields

    def get_handed_over_by(self, form: SignedForm) -> str:
        return _name(form.handed_over_by) or ""

    def get_decided_by(self, form: SignedForm) -> str | None:
        return _name(form.decided_by)

    def get_voided_by(self, form: SignedForm) -> str | None:
        return _name(form.voided_by)


class DecisionSerializer(serializers.Serializer[None]):
    decision = serializers.ChoiceField(choices=TreatmentDecision.choices)
    note = serializers.CharField(max_length=500, allow_blank=True, default="")


class VoidFormSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(max_length=500)


class SignedFormViewSet(
    TenantScopedViewSetMixin[SignedForm],
    HistoryViewSetMixin[SignedForm],
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[SignedForm],
):
    """Reading covers the visits a person sees and earlier forms of the same clients; deciding
    and voiding only the visits themselves. A sealed form is only for reading, and only for whoever
    may remove a client's data."""

    queryset = SignedForm.objects.select_related(
        "client__tenant", "handed_over_by", "decided_by", "voided_by"
    )
    serializer_class = SignedFormSerializer
    permission_classes = [IsAuthenticated, HasPerm(Perm.TREATMENT_RECORDS)]

    def get_queryset(self) -> QuerySet[SignedForm]:
        membership = current_membership(self.request)
        visits = visible_visits(membership, Booking.objects.for_tenant(membership.tenant))
        seen = Q(booking__in=visits)
        reading = self.request.method in SAFE_METHODS
        if reading:
            seen |= Q(client__in=visits.values("client"))
        forms = super().get_queryset().filter(seen)
        if reading and membership.has_perm(Perm.REMOVE_CLIENT_DATA):
            return forms
        return forms.filter(sealed_at=None)

    def get_object(self) -> SignedForm:
        # Every way to one form goes through here, its history too.
        form = super().get_object()
        user = current_membership(self.request).user
        kind = AccessKind.PDF if self.action == "pdf" else AccessKind.FORM
        log_access(user, form.client, kind, form=form)
        return form

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def pdf(self, request: Request, *args: Any, **kwargs: Any) -> FileResponse:
        """The signed form as a PDF, shown in the browser."""
        form = stored_pdf(self.get_object())
        name = f"{form.content['form']['name']}, {form.signed_on:%Y-%m-%d}.pdf"
        response = FileResponse(form.pdf.open("rb"), content_type="application/pdf", filename=name)
        # Health information: the browser must not keep it.
        response["Cache-Control"] = "private, no-store"
        return response

    def _shown(self, form: SignedForm) -> Response:
        return Response(self.get_serializer(self.get_queryset().get(pk=form.pk)).data)

    @extend_schema(request=DecisionSerializer, responses=SignedFormSerializer)
    @action(detail=True, methods=["post"])
    def decision(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """After reading the answers: the treatment can be done, or it is not done and why."""
        form = self.get_object()
        data = DecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = current_membership(request).user
        note = data.validated_data["note"].strip()
        return self._shown(decide(form, user, data.validated_data["decision"], note))

    @extend_schema(request=VoidFormSerializer, responses=SignedFormSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """A form signed by mistake. It stays readable; the client signs a new one."""
        form = self.get_object()
        data = VoidFormSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = current_membership(request).user
        return self._shown(void_form(form, user, data.validated_data["reason"]))
