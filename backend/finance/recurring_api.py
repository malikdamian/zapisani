"""Recurring expenses and their entries to confirm (FIN-4).

Reading needs view_finance; changes, confirming and skipping also manage_finance.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

from django.db import models, transaction
from django.db.models import Max
from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.permissions import current_membership

from .api import FINANCE_PERMISSIONS
from .expenses_api import ensure_selectable
from .models import (
    CENT,
    ExpenseCategory,
    OccurrenceStatus,
    RecurringExpense,
    RecurringExpenseOccurrence,
    VatRate,
)
from .recurring import NotPending, confirm, create_due_entries, next_due_date, skip


class PastMonths(models.TextChoices):
    PENDING = "pending"
    SKIPPED = "skipped"


class RecurringExpenseSerializer(TenantScopedModelSerializer[RecurringExpense]):
    next_due_date = serializers.SerializerMethodField()
    past_months = serializers.ChoiceField(
        choices=PastMonths.choices,
        default=PastMonths.PENDING,
        write_only=True,
        help_text="Only when adding one with a first payment date in an earlier month: its "
        "entries before the current month wait for confirmation or are skipped.",
    )

    class Meta:
        model = RecurringExpense
        fields = [
            "id",
            "name",
            "category",
            "gross_amount",
            "vat_rate",
            "supplier",
            "payment_method",
            "frequency",
            "first_due_date",
            "end_date",
            "is_archived",
            "next_due_date",
            "past_months",
        ]
        extra_kwargs = {
            "vat_rate": {
                "help_text": "Empty, 23 or 8; expenses get the net amount calculated from it."
            },
            "first_due_date": {"help_text": "Also sets the payment day of every later month."},
        }

    @extend_schema_field(
        serializers.DateField(allow_null=True, help_text="Empty when it ended or is archived.")
    )
    def get_next_due_date(self, recurring: RecurringExpense) -> date | None:
        return next_due_date(recurring)

    def validate_category(self, category: ExpenseCategory) -> ExpenseCategory:
        if self.instance is None or self.instance.category_id != category.pk:
            ensure_selectable(category)
        return category

    def validate_vat_rate(self, rate: str) -> str:
        if rate == VatRate.OTHER:
            raise serializers.ValidationError(
                _("Choose 23%, 8% or no VAT. Another rate can be set on the expense itself.")
            )
        return rate

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        current = (
            {"first_due_date": self.instance.first_due_date, "end_date": self.instance.end_date}
            if self.instance is not None
            else {}
        )
        values = current | attrs
        end = values.get("end_date")
        if end is not None and end < values["first_due_date"]:
            raise serializers.ValidationError(
                {"end_date": _("The end date cannot be before the first payment date.")}
            )
        return attrs


class RecurringExpenseBriefSerializer(serializers.ModelSerializer[RecurringExpense]):
    class Meta:
        model = RecurringExpense
        fields = [
            "id",
            "name",
            "category",
            "gross_amount",
            "vat_rate",
            "supplier",
            "payment_method",
            "is_archived",
        ]


class RecurringExpenseOccurrenceSerializer(TenantScopedModelSerializer[RecurringExpenseOccurrence]):
    recurring_expense = RecurringExpenseBriefSerializer(
        read_only=True, help_text="Its current values; they become the expense when confirmed."
    )

    class Meta:
        model = RecurringExpenseOccurrence
        fields = ["id", "recurring_expense", "due_date", "status", "expense"]
        read_only_fields = fields


class OccurrenceConfirmSerializer(serializers.Serializer[dict[str, Any]]):
    gross_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=CENT,
        required=False,
        help_text="The amount of the recurring expense when not sent.",
    )
    date = serializers.DateField(required=False, help_text="The due date when not sent.")


class OccurrenceConfirmAllSerializer(serializers.Serializer[dict[str, Any]]):
    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=500)


# django-filter has no type hints.
class OccurrenceFilter(filters.FilterSet):  # type: ignore[misc]
    status = filters.ChoiceFilter(choices=OccurrenceStatus.choices)
    recurring_expense = filters.NumberFilter()

    class Meta:
        model = RecurringExpenseOccurrence
        fields: list[str] = []


@contextmanager
def entry_must_be_pending() -> Iterator[None]:
    try:
        yield
    except NotPending:
        raise serializers.ValidationError(
            {"detail": _("This entry is already confirmed or skipped.")}
        ) from None


class RecurringExpenseViewSet(
    TenantScopedViewSetMixin[RecurringExpense],
    HistoryViewSetMixin[RecurringExpense],
    PartialUpdateMixin[RecurringExpense],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[RecurringExpense],
):
    """Fixed costs, archived instead of deleted. Saving one creates its entries already due."""

    queryset = RecurringExpense.objects.annotate(last_due_date=Max("occurrences__due_date"))
    serializer_class = RecurringExpenseSerializer
    permission_classes = FINANCE_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[RecurringExpense]) -> None:
        past_months = serializer.validated_data.pop("past_months")
        super().perform_create(serializer)
        self._create_due_entries(serializer, skip_past_months=past_months == PastMonths.SKIPPED)

    def perform_update(self, serializer: BaseSerializer[RecurringExpense]) -> None:
        serializer.validated_data.pop("past_months", None)
        super().perform_update(serializer)
        self._create_due_entries(serializer)

    def _create_due_entries(
        self, serializer: BaseSerializer[RecurringExpense], *, skip_past_months: bool = False
    ) -> None:
        recurring = serializer.instance
        assert isinstance(recurring, RecurringExpense)
        create_due_entries(recurring, skip_past_months=skip_past_months)
        # Loaded again, so the answer shows the next due date after the entries just made.
        serializer.instance = self.get_queryset().get(pk=recurring.pk)


class RecurringExpenseOccurrenceViewSet(
    TenantScopedViewSetMixin[RecurringExpenseOccurrence],
    HistoryViewSetMixin[RecurringExpenseOccurrence],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[RecurringExpenseOccurrence],
):
    """Due dates of recurring expenses. Filter with ``status=pending`` for the ones to confirm."""

    queryset = RecurringExpenseOccurrence.objects.select_related("recurring_expense")
    serializer_class = RecurringExpenseOccurrenceSerializer
    permission_classes = FINANCE_PERMISSIONS
    filter_backends = [DjangoFilterBackend]
    filterset_class = OccurrenceFilter

    @extend_schema(request=OccurrenceConfirmSerializer, filters=False)
    @action(detail=True, methods=["post"])
    def confirm(self, request: Request, pk: str | None = None) -> Response:
        """Add the expense, with a changed amount or date if they are sent."""
        occurrence = self.get_object()
        data = OccurrenceConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        category = occurrence.recurring_expense.category
        if not category.is_selectable:
            raise serializers.ValidationError(
                {
                    "detail": _(
                        "The category of this recurring expense is archived. "
                        "Choose another one in the recurring expense."
                    )
                }
            )
        values = data.validated_data
        with entry_must_be_pending():
            confirm(
                occurrence,
                user=current_membership(request).user,
                gross_amount=values.get("gross_amount"),
                on=values.get("date"),
            )
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(
        request=OccurrenceConfirmAllSerializer,
        responses=RecurringExpenseOccurrenceSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["post"], url_path="confirm-all")
    def confirm_all(self, request: Request) -> Response:
        """Add the expenses of many entries as they are: all of them or none."""
        data = OccurrenceConfirmAllSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ids = set(data.validated_data["ids"])
        user = current_membership(request).user
        with transaction.atomic():
            entries = list(
                self.get_queryset()
                .filter(pk__in=ids)
                .select_related("recurring_expense__category__group")
                .order_by("due_date", "pk")
            )
            if len(entries) != len(ids):
                raise serializers.ValidationError({"ids": [_("Some of the entries do not exist.")]})
            for occurrence in entries:
                recurring = occurrence.recurring_expense
                if not recurring.category.is_selectable:
                    raise serializers.ValidationError(
                        {
                            "detail": _(
                                "The category of the recurring expense “%(name)s” is archived. "
                                "Choose another one in it."
                            )
                            % {"name": recurring.name}
                        }
                    )
                try:
                    confirm(occurrence, user=user)
                except NotPending:
                    raise serializers.ValidationError(
                        {"detail": _("Some of the entries are already confirmed or skipped.")}
                    ) from None
        confirmed = self.get_queryset().filter(pk__in=ids).order_by("due_date", "pk")
        return Response(self.get_serializer(confirmed, many=True).data)

    @extend_schema(request=None, filters=False)
    @action(detail=True, methods=["post"])
    def skip(self, request: Request, pk: str | None = None) -> Response:
        """Mark the entry as skipped: it never becomes an expense."""
        with entry_must_be_pending():
            skip(self.get_object())
        return Response(self.get_serializer(self.get_object()).data)
