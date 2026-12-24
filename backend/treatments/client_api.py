"""Health data on the client card (TRT-8): what there is, who opened it and the consent."""

import datetime as dt
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from bookings.models import Booking
from bookings.visits import visible_visits
from clients.models import Client
from core.api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Perm, User
from core.permissions import HasPerm, ReadsClients, current_membership
from finance.recurring import tenant_today

from .access import active_withdrawal, last_form, withdraw_consent
from .models import AccessKind, SensitiveAccess, SignedForm, TreatmentRecord

LOG_ROWS = 200


def _name(user: User) -> str:
    return user.get_full_name() or user.email


class ClientFormRowSerializer(TenantScopedModelSerializer[SignedForm]):
    """Without the answers; ``signed-forms/{id}/`` has them and logs who opened it."""

    name = serializers.CharField(source="version.template.name", read_only=True)
    needs_check = serializers.BooleanField(read_only=True)

    class Meta:
        model = SignedForm
        fields = [
            "id",
            "name",
            "booking",
            "signed_on",
            "signed_at",
            "needs_check",
            "decision",
            "voided_at",
            "sealed_until",
        ]
        read_only_fields = fields


class ClientRecordRowSerializer(TenantScopedModelSerializer[TreatmentRecord]):
    """Without the settings and notes; ``treatment-records/{id}/`` has them."""

    service = serializers.CharField(source="item.service.name", read_only=True)
    starts_at = serializers.DateTimeField(source="item.starts_at", read_only=True)
    person = serializers.CharField(source="item.staff_member.__str__", read_only=True)
    booking = serializers.IntegerField(source="item.booking_id", read_only=True)

    class Meta:
        model = TreatmentRecord
        fields = ["id", "service", "starts_at", "person", "booking"]
        read_only_fields = fields


class ClientTreatmentsSerializer(serializers.Serializer[None]):
    forms = ClientFormRowSerializer(many=True, help_text="The newest first.")
    records = ClientRecordRowSerializer(many=True, help_text="The newest first.")


class AccessSerializer(TenantScopedModelSerializer[SensitiveAccess]):
    person = serializers.SerializerMethodField()
    opened_at = serializers.DateTimeField(source="created_at", read_only=True)
    kind = serializers.ChoiceField(choices=AccessKind.choices, read_only=True)
    name = serializers.SerializerMethodField(
        help_text="Of the form or the service. Empty when it was deleted meanwhile."
    )
    day = serializers.SerializerMethodField(help_text="When it was signed or the visit started.")

    class Meta:
        model = SensitiveAccess
        fields = ["id", "opened_at", "person", "kind", "name", "day"]
        read_only_fields = fields

    def get_person(self, row: SensitiveAccess) -> str:
        return _name(row.user)

    def get_name(self, row: SensitiveAccess) -> str:
        if row.form:
            return row.form.version.template.name
        return row.record.item.service.name if row.record else ""

    def get_day(self, row: SensitiveAccess) -> dt.datetime | None:
        if row.form:
            return row.form.signed_at
        if row.record:
            return row.record.item.starts_at
        items = row.booking.items.all() if row.booking else []
        return min((item.starts_at for item in items), default=None)


class HealthConsentSerializer(serializers.Serializer[None]):
    signed_on = serializers.DateField(
        allow_null=True, help_text="The day of her last form. Null when she signed none."
    )
    withdrawn_on = serializers.DateField(
        allow_null=True, help_text="Null also when she signed a new form after it."
    )
    recorded_by = serializers.CharField(allow_null=True)


class WithdrawalSerializer(serializers.Serializer[None]):
    withdrawn_on = serializers.DateField()

    def validate_withdrawn_on(self, day: dt.date) -> dt.date:
        if day > tenant_today(self.context["tenant"]):
            raise serializers.ValidationError(_("The date cannot be in the future."))
        return day


class ClientTreatmentsViewSet(TenantScopedViewSetMixin[Client], viewsets.GenericViewSet[Client]):
    """``clients/{id}/treatments/``: every form and record, for whoever sees a visit of hers."""

    queryset = Client.objects.all()
    permission_classes = [IsAuthenticated, HasPerm(Perm.TREATMENT_RECORDS)]

    def get_queryset(self) -> QuerySet[Client]:
        membership = current_membership(self.request)
        visits = visible_visits(membership, Booking.objects.for_tenant(membership.tenant))
        return super().get_queryset().filter(pk__in=visits.values("client"))

    @extend_schema(operation_id="clients_treatments_retrieve", responses=ClientTreatmentsSerializer)
    def show(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        client = self.get_object()
        forms = SignedForm.objects.filter(client=client).select_related("version__template")
        if not current_membership(request).has_perm(Perm.REMOVE_CLIENT_DATA):
            forms = forms.filter(sealed_at=None)
        records = TreatmentRecord.objects.filter(item__booking__client=client).select_related(
            "item__service", "item__staff_member"
        )
        found = {
            "forms": forms.defer("content").order_by("-signed_at", "-pk"),
            "records": records.order_by("-item__starts_at", "-pk"),
        }
        context = self.get_serializer_context()
        return Response(ClientTreatmentsSerializer(found, context=context).data)  # type: ignore[arg-type]


class AccessLogViewSet(TenantScopedViewSetMixin[Client], viewsets.GenericViewSet[Client]):
    """``clients/{id}/treatments/log/``: who opened her health data."""

    queryset = Client.objects.all()
    # The same person answers for removing the data; by default the owner.
    permission_classes = [IsAuthenticated, HasPerm(Perm.REMOVE_CLIENT_DATA), ReadsClients]

    @extend_schema(
        operation_id="clients_treatments_log_list", responses=AccessSerializer(many=True)
    )
    def show(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The last 200 openings, the newest first."""
        rows = (
            SensitiveAccess.objects.filter(client=self.get_object())
            .select_related("user", "form__version__template", "record__item__service", "booking")
            .prefetch_related("booking__items")
            .defer("form__content", "form__version__blocks")[:LOG_ROWS]
        )
        context = self.get_serializer_context()
        return Response(AccessSerializer(rows, many=True, context=context).data)


class HealthConsentViewSet(TenantScopedViewSetMixin[Client], viewsets.GenericViewSet[Client]):
    """``clients/{id}/health-consent/``, next to her other consents. No health data."""

    queryset = Client.objects.all()
    permission_classes = [IsAuthenticated, HasPerm(write=Perm.MANAGE_CLIENTS), ReadsClients]

    def _state(self, client: Client) -> Response:
        form, withdrawal = last_form(client), active_withdrawal(client)
        state = {
            "signed_on": form.signed_on if form else None,
            "withdrawn_on": withdrawal.withdrawn_on if withdrawal else None,
            "recorded_by": _name(withdrawal.recorded_by) if withdrawal else None,
        }
        return Response(HealthConsentSerializer(state).data)  # type: ignore[arg-type]

    @extend_schema(
        operation_id="clients_health_consent_retrieve", responses=HealthConsentSerializer
    )
    def show(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._state(self.get_object())

    @extend_schema(
        operation_id="clients_health_consent_withdraw",
        request=WithdrawalSerializer,
        responses=HealthConsentSerializer,
    )
    def withdraw(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Records that she took the consent back. Her forms stay until somebody removes them."""
        client = self.get_object()
        membership = current_membership(request)
        data = WithdrawalSerializer(data=request.data, context={"tenant": membership.tenant})
        data.is_valid(raise_exception=True)
        withdraw_consent(client, membership.user, data.validated_data["withdrawn_on"])
        return self._state(client)
