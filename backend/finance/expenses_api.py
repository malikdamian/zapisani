"""Expenses and their attachments (FIN-2). Reading needs view_finance, changes manage_finance."""

from decimal import Decimal
from pathlib import PurePath
from typing import Any, cast

from django.core.files import File
from django.db import models, transaction
from django.db.models import Count, F, Max, Sum, Value
from django.db.models.functions import Coalesce, Lower
from django.http import FileResponse, HttpResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.fields import Field
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryUserSerializer,
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.permissions import current_membership
from core.tenancy import request_tenant

from .api import FINANCE_PERMISSIONS
from .attachments import MAX_ATTACHMENT_SIZE, detect_file_type
from .exports import expense_table
from .exports_api import EXPORT_PERMISSIONS, FILE_RESPONSES, ExportQuerySerializer, list_export
from .filters import ExpenseFilter
from .models import (
    Expense,
    ExpenseAttachment,
    ExpenseCategory,
    PaymentMethod,
    VatRate,
    net_from_gross,
)

RECENT_CATEGORIES = 5


def ensure_selectable(category: ExpenseCategory, field: str | None = None) -> None:
    if not category.is_selectable:
        message = _("This category is archived or filled in automatically.")
        raise serializers.ValidationError({field: message} if field else message)


def cash_box_in_line(instance: Expense | None, attrs: dict[str, Any]) -> dict[str, Any]:
    """Only cash comes from the cash box: another payment method takes the expense out of it."""
    method = attrs.get("payment_method", instance.payment_method if instance else None)
    if method == PaymentMethod.CASH:
        return attrs
    if attrs.get("from_cash_box"):
        raise serializers.ValidationError(
            {"from_cash_box": _("Only cash can be paid from the cash box.")}
        )
    if instance is not None and instance.from_cash_box:
        return attrs | {"from_cash_box": False}
    return attrs


class ExpenseAttachmentSerializer(TenantScopedModelSerializer[ExpenseAttachment]):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = ExpenseAttachment
        fields = ["id", "expense", "name", "content_type", "size", "is_archived", "created_at"]
        fields += ["file_url"]
        read_only_fields = ["expense", "name", "content_type", "size", "created_at"]

    def get_file_url(self, attachment: ExpenseAttachment) -> str:
        return reverse("expenseattachment-file", kwargs={"pk": attachment.pk})


class ExpenseAttachmentUploadSerializer(TenantScopedModelSerializer[ExpenseAttachment]):
    class Meta:
        model = ExpenseAttachment
        fields = ["expense", "file"]

    def validate_file(self, file: File[bytes]) -> File[bytes]:
        if (file.size or 0) > MAX_ATTACHMENT_SIZE:
            raise serializers.ValidationError(_("The file is larger than 10 MB."))
        return file

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        file: File[bytes] = attrs["file"]
        file_type = detect_file_type(file)
        if file_type is None:
            raise serializers.ValidationError({"file": _("Add a PDF, JPEG, PNG or WebP file.")})
        name = PurePath(file.name or "").name or f"attachment{file_type.extension}"
        return attrs | {"name": name, "content_type": file_type.content_type, "size": file.size}


class ExpenseSerializer(TenantScopedModelSerializer[Expense]):
    vat_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, allow_null=True
    )
    attachments = serializers.SerializerMethodField()
    created_by = HistoryUserSerializer(
        read_only=True, allow_null=True, help_text="Empty for expenses the app added itself."
    )

    class Meta:
        model = Expense
        fields = [
            "id",
            "date",
            "gross_amount",
            "net_amount",
            "vat_rate",
            "vat_amount",
            "category",
            "supplier",
            "payment_method",
            "from_cash_box",
            "description",
            "is_archived",
            "attachments",
            "created_by",
            "created_at",
        ]
        read_only_fields = ["created_at"]
        extra_kwargs = {
            "net_amount": {
                "help_text": "Calculated from the gross amount for the 23% and 8% rates when "
                "it is not sent."
            },
            "from_cash_box": {
                "help_text": "Only with cash; turned off when another payment method is chosen."
            },
        }

    @extend_schema_field(ExpenseAttachmentSerializer(many=True))
    def get_attachments(self, expense: Expense) -> Any:
        active = [item for item in expense.attachments.all() if not item.is_archived]
        return ExpenseAttachmentSerializer(active, many=True, context=self.context).data

    def validate_category(self, category: ExpenseCategory) -> ExpenseCategory:
        if self.instance is None or self.instance.category_id != category.pk:
            ensure_selectable(category)
        return category

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Keeps the net amount in line with the gross amount and the VAT rate."""
        instance = self.instance
        attrs = cash_box_in_line(instance, attrs)
        if "net_amount" in attrs:
            net: Decimal | None = attrs["net_amount"]
        elif instance is not None and not {"gross_amount", "vat_rate"} & attrs.keys():
            return attrs
        else:
            net = None
        current: dict[str, Any] = (
            {"gross_amount": instance.gross_amount, "vat_rate": instance.vat_rate}
            if instance is not None
            else {"vat_rate": ""}
        )
        values = current | attrs
        gross: Decimal = values["gross_amount"]
        rate: str = values["vat_rate"]
        if not rate:
            if net is not None:
                raise serializers.ValidationError(
                    {"vat_rate": _("Choose the VAT rate for the net amount.")}
                )
        elif net is None:
            net = net_from_gross(gross, rate)
            if net is None:
                raise serializers.ValidationError({"net_amount": _("Enter the net amount.")})
        if net is not None and net > gross:
            raise serializers.ValidationError(
                {"net_amount": _("The net amount cannot be higher than the gross amount.")}
            )
        return attrs | {"net_amount": net}


class ExpenseSummarySerializer(serializers.Serializer[dict[str, Any]]):
    count = serializers.IntegerField()
    gross_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    vat_total = serializers.DecimalField(
        max_digits=12, decimal_places=2, help_text="VAT of the expenses with a known net amount."
    )


class SupplierSuggestionSerializer(serializers.Serializer[Expense]):
    name = serializers.CharField(source="supplier")
    category = serializers.IntegerField(source="category_id")
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices)
    vat_rate = serializers.ChoiceField(choices=VatRate.choices, allow_blank=True)


class ExpenseFormDefaultsSerializer(serializers.Serializer[dict[str, Any]]):
    vat_rate = serializers.ChoiceField(
        choices=VatRate.choices,
        allow_blank=True,
        help_text="The rate of the last expense added by hand; empty without one.",
    )
    recent_categories = serializers.ListField(
        child=serializers.IntegerField(),
        help_text=f"Categories of the expenses added by hand most recently, newest first, at "
        f"most {RECENT_CATEGORIES}. Only ones a new expense can use.",
    )


class ExpenseBulkAction(models.TextChoices):
    ARCHIVE = "archive"
    RESTORE = "restore"
    SET_CATEGORY = "set_category"


class ExpenseBulkSerializer(serializers.Serializer[None]):
    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=500)
    action = serializers.ChoiceField(choices=ExpenseBulkAction.choices)
    category = serializers.PrimaryKeyRelatedField(
        queryset=ExpenseCategory.objects.none(),
        required=False,
        help_text="The new category, for set_category.",
    )

    def get_fields(self) -> dict[str, Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        tenant = request_tenant(self.context.get("request"))
        if tenant is not None:
            category = cast(serializers.PrimaryKeyRelatedField[ExpenseCategory], fields["category"])
            category.queryset = ExpenseCategory.objects.for_tenant(tenant)
        return fields

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["action"] == ExpenseBulkAction.SET_CATEGORY:
            category = attrs.get("category")
            if category is None:
                raise serializers.ValidationError({"category": _("Choose the category.")})
            ensure_selectable(category, "category")
        return attrs


class ExpenseViewSet(
    TenantScopedViewSetMixin[Expense],
    HistoryViewSetMixin[Expense],
    PartialUpdateMixin[Expense],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Expense],
):
    """Expenses, newest first. Archived instead of deleted; filter with ``is_archived=false``."""

    queryset = Expense.objects.select_related("created_by").prefetch_related("attachments")
    serializer_class = ExpenseSerializer
    permission_classes = FINANCE_PERMISSIONS
    filter_backends = [DjangoFilterBackend]
    filterset_class = ExpenseFilter

    def perform_create(self, serializer: BaseSerializer[Expense]) -> None:
        membership = current_membership(self.request)
        serializer.save(tenant=membership.tenant, created_by=membership.user)

    @extend_schema(responses=ExpenseSummarySerializer, filters=True)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        """Totals of the expenses that the same filters return."""
        totals = (
            self.filter_queryset(self.get_queryset())
            .prefetch_related(None)
            .aggregate(
                count=Count("pk"),
                gross_total=Coalesce(Sum("gross_amount"), Value(Decimal(0))),
                vat_total=Coalesce(
                    Sum(F("gross_amount") - F("net_amount")),
                    Value(Decimal(0)),
                    output_field=models.DecimalField(max_digits=12, decimal_places=2),
                ),
            )
        )
        return Response(ExpenseSummarySerializer(totals).data)

    @extend_schema(parameters=[ExportQuerySerializer], responses=FILE_RESPONSES, filters=True)
    @action(detail=False, methods=["get"], permission_classes=EXPORT_PERMISSIONS)
    def export(self, request: Request) -> HttpResponse:
        """The expenses that the same filters return, as an XLSX or CSV file."""
        return list_export(request, expense_table(self.filter_queryset(self.get_queryset())))

    @extend_schema(
        parameters=[OpenApiParameter("search", str, description="Part of the supplier's name.")],
        responses=SupplierSuggestionSerializer(many=True),
        filters=False,
    )
    @action(detail=False, methods=["get"])
    def suppliers(self, request: Request) -> Response:
        """Suppliers of earlier expenses, most recent first, with the category and payment
        method of their last expense, so the form can fill them in."""
        expenses = self.get_queryset().prefetch_related(None).filter(is_archived=False)
        expenses = expenses.exclude(supplier="")
        search = request.query_params.get("search", "").strip()
        if search:
            expenses = expenses.filter(supplier__icontains=search)
        latest = list(
            expenses.annotate(key=Lower("supplier")).order_by("key", "-date", "-pk").distinct("key")
        )
        latest.sort(key=lambda expense: (expense.date, expense.pk), reverse=True)
        return Response([SupplierSuggestionSerializer(item).data for item in latest[:10]])

    @extend_schema(responses=ExpenseFormDefaultsSerializer, filters=False)
    @action(detail=False, methods=["get"], url_path="form-defaults")
    def form_defaults(self, request: Request) -> Response:
        """What the form for a new expense starts with. Expenses from recurring entries are
        left out, so the rent does not decide the VAT rate of the next receipt."""
        expenses = (
            self.get_queryset()
            .prefetch_related(None)
            .filter(is_archived=False, recurring_occurrence__isnull=True)
        )
        last = expenses.order_by("-created_at", "-pk").first()
        recent = (
            expenses.filter(
                category__is_archived=False,
                category__group__is_archived=False,
                category__group__system_key="",
            )
            .values("category_id")
            .annotate(latest=Max("created_at"))
            .order_by("-latest")
            .values_list("category_id", flat=True)[:RECENT_CATEGORIES]
        )
        data = {"vat_rate": last.vat_rate if last else "", "recent_categories": list(recent)}
        return Response(ExpenseFormDefaultsSerializer(data).data)

    @extend_schema(request=ExpenseBulkSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def bulk(self, request: Request) -> Response:
        """Archives, restores or recategorises many expenses: all of them or none."""
        data = ExpenseBulkSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        ids = set(data.validated_data["ids"])
        bulk_action = data.validated_data["action"]
        tenant = current_membership(request).tenant
        with transaction.atomic():
            expenses = list(
                Expense.objects.for_tenant(tenant).filter(pk__in=ids).select_for_update()
            )
            if len(expenses) != len(ids):
                raise serializers.ValidationError(
                    {"ids": [_("Some of the expenses do not exist.")]}
                )
            for expense in expenses:
                if bulk_action == ExpenseBulkAction.SET_CATEGORY:
                    changed = expense.category != data.validated_data["category"]
                    expense.category = data.validated_data["category"]
                else:
                    archived = bulk_action == ExpenseBulkAction.ARCHIVE
                    changed = expense.is_archived != archived
                    expense.is_archived = archived
                # Each expense is saved on its own, so its history records the change.
                if changed:
                    expense.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExpenseAttachmentViewSet(
    TenantScopedViewSetMixin[ExpenseAttachment],
    HistoryViewSetMixin[ExpenseAttachment],
    PartialUpdateMixin[ExpenseAttachment],
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[ExpenseAttachment],
):
    """``POST`` uploads one file; ``PATCH`` with ``is_archived`` removes or restores it."""

    queryset = ExpenseAttachment.objects.all()
    serializer_class = ExpenseAttachmentSerializer
    permission_classes = FINANCE_PERMISSIONS
    parser_classes = [JSONParser, MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ExpenseAttachmentUploadSerializer},
        responses={201: ExpenseAttachmentSerializer},
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        upload = ExpenseAttachmentUploadSerializer(data=request.data, context={"request": request})
        upload.is_valid(raise_exception=True)
        membership = current_membership(request)
        attachment = upload.save(tenant=membership.tenant, created_by=membership.user)
        data = self.get_serializer(attachment).data
        return Response(data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def file(self, request: Request, *args: Any, **kwargs: Any) -> FileResponse:
        """The file itself, shown in the browser (inline)."""
        attachment = self.get_object()
        if attachment.is_archived:
            raise NotFound()
        response = FileResponse(
            attachment.file.open("rb"),
            content_type=attachment.content_type,
            filename=attachment.name,
        )
        response["Cache-Control"] = "private, max-age=3600"
        return response
