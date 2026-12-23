"""The cash desk (FIN-8, FIN-9): the front desk records payments and expenses paid from the
cash box, and closes the day by counting the box.

It needs only ``cash_desk``, so it has its own endpoints: they never open the Finance lists,
totals or staff costs. Without ``view_finance`` a person sees only today, and without
``manage_finance`` changes only today's entries. A closed day cannot be changed here until
someone with ``manage_finance`` reopens it.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import QuerySet, Sum
from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from bookings.visits import open_visits
from core.api import PartialUpdateMixin, TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Membership, Perm, Tenant
from core.permissions import HasPerm, current_membership
from staff.models import StaffMember

from .expenses_api import ExpenseAttachmentSerializer, ExpenseAttachmentUploadSerializer
from .models import (
    CashDayClose,
    Expense,
    ExpenseCategory,
    PaymentMethod,
    Revenue,
    RevenueSource,
)
from .recurring import tenant_today
from .revenue_api import SALE_PREFETCH, SALE_RELATED, RevenueSaleSerializer, refuse_sale_entry

CASH_DESK_PERMISSIONS: list[type[BasePermission]] = [IsAuthenticated, HasPerm(Perm.CASH_DESK)]
ZERO = Decimal(0)


def may_see_day(membership: Membership, day: date) -> bool:
    return day == tenant_today(membership.tenant) or membership.has_perm(Perm.VIEW_FINANCE)


def may_change_day(membership: Membership, day: date) -> bool:
    return day == tenant_today(membership.tenant) or membership.has_perm(Perm.MANAGE_FINANCE)


def active_closes(tenant: Tenant) -> QuerySet[CashDayClose]:
    return CashDayClose.objects.for_tenant(tenant).filter(is_archived=False)


def cash_change(tenant: Tenant, **dates: Any) -> Decimal:
    """Cash payments minus cash box expenses of the days that ``dates`` filters."""
    cash_in = (
        Revenue.objects.for_tenant(tenant)
        .filter(is_whole_month=False, is_archived=False, payment_method=PaymentMethod.CASH)
        .filter(**dates)
        .aggregate(total=Sum("gross_amount"))["total"]
    )
    cash_out = (
        Expense.objects.for_tenant(tenant)
        .filter(from_cash_box=True, is_archived=False)
        .filter(**dates)
        .aggregate(total=Sum("gross_amount"))["total"]
    )
    return (cash_in or ZERO) - (cash_out or ZERO)


def opening_cash(tenant: Tenant, day: date) -> Decimal | None:
    """The cash in the box when ``day`` starts; unknown before the first close.

    It is what the last close left, changed by the days after it that nobody closed.
    """
    last = active_closes(tenant).filter(date__lt=day).order_by("-date").first()
    if last is None:
        return None
    return last.left_cash + cash_change(tenant, date__gt=last.date, date__lt=day)


def typed_opening_cash(tenant: Tenant, day: date) -> Decimal | None:
    """The opening cash of ``day`` from before it was reopened, for the first closed day: no
    earlier close says it, so it would have to be typed again."""
    reopened = (
        CashDayClose.objects.for_tenant(tenant)
        .filter(date=day, is_archived=True)
        .order_by("-pk")
        .first()
    )
    return reopened.opening_cash if reopened else None


class CashDeskModelSerializer[M: Revenue | Expense | CashDayClose](TenantScopedModelSerializer[M]):
    staff_member_name = serializers.SerializerMethodField()

    def get_staff_member_name(self, item: M) -> str | None:
        return str(item.staff_member) if item.staff_member else None

    def membership(self) -> Membership:
        return current_membership(self.context["request"])

    def validate_date(self, day: date) -> date:
        if not may_change_day(self.membership(), day):
            raise serializers.ValidationError(_("At the cash desk you can only record today."))
        return day

    def validate_staff_member(self, person: StaffMember | None) -> StaffMember | None:
        changed = self.instance is None or self.instance.staff_member_id != getattr(
            person, "pk", None
        )
        if person is not None and not person.is_active and changed:
            raise serializers.ValidationError(_("This person is no longer active."))
        return person


class CashDeskEntrySerializer[M: Revenue | Expense](CashDeskModelSerializer[M]):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        tenant = self.membership().tenant
        if self.instance is None:
            days = {attrs.get("date") or tenant_today(tenant)}
        else:
            days = {self.instance.date, attrs.get("date", self.instance.date)}
        if active_closes(tenant).filter(date__in=days).exists():
            raise serializers.ValidationError(_("This day is closed."))
        return attrs


class CashDeskPaymentSerializer(CashDeskEntrySerializer[Revenue]):
    source_name = serializers.CharField(source="source.name", read_only=True)
    sale_info = RevenueSaleSerializer(source="sale", read_only=True, allow_null=True)

    class Meta:
        model = Revenue
        fields = [
            "id",
            "date",
            "source",
            "source_name",
            "gross_amount",
            "payment_method",
            "staff_member",
            "staff_member_name",
            "note",
            "is_archived",
            "sale",
            "sale_info",
            "created_at",
        ]
        read_only_fields = ["sale", "created_at"]
        extra_kwargs = {
            "date": {"required": False, "help_text": "Today when not sent."},
            "payment_method": {"required": True, "allow_blank": False},
            "staff_member": {"help_text": "Who received the money."},
            "sale": {"help_text": "Set when checkout wrote the entry: it is read-only."},
        }

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        refuse_sale_entry(self.instance)
        return super().validate(attrs)

    def validate_source(self, source: RevenueSource) -> RevenueSource:
        if source.is_archived and (self.instance is None or self.instance.source_id != source.pk):
            raise serializers.ValidationError(_("This source is archived."))
        return source


class CashDeskExpenseSerializer(CashDeskEntrySerializer[Expense]):
    category_name = serializers.CharField(source="category.name", read_only=True)
    attachment_count = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            "id",
            "date",
            "category",
            "category_name",
            "gross_amount",
            "supplier",
            "staff_member",
            "staff_member_name",
            "description",
            "is_archived",
            "attachment_count",
            "created_at",
        ]
        read_only_fields = ["created_at"]
        extra_kwargs = {
            "date": {"required": False, "help_text": "Today when not sent."},
            "category": {"help_text": "A category available at the cash desk."},
            "staff_member": {"help_text": "Who paid the money out of the cash box."},
        }

    def get_attachment_count(self, expense: Expense) -> int:
        return sum(1 for item in expense.attachments.all() if not item.is_archived)

    def validate_category(self, category: ExpenseCategory) -> ExpenseCategory:
        changed = self.instance is None or self.instance.category_id != category.pk
        if changed and not (category.at_cash_desk and category.is_selectable):
            raise serializers.ValidationError(_("This category is not available at the cash desk."))
        return category


class ReceiptUploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField(help_text="PDF, JPEG, PNG or WebP, up to 10 MB.")


class CashDeskEntryViewSetMixin[M: Revenue | Expense](
    TenantScopedViewSetMixin[M],
    PartialUpdateMixin[M],
    mixins.CreateModelMixin,
):
    """``POST`` adds an entry, ``PATCH`` changes or archives it (``is_archived``)."""

    permission_classes = CASH_DESK_PERMISSIONS

    def get_queryset(self) -> QuerySet[M]:
        entries = super().get_queryset()
        membership = current_membership(self.request)
        if membership.has_perm(Perm.MANAGE_FINANCE):
            return entries
        return entries.filter(date=tenant_today(membership.tenant))

    def entry_defaults(self) -> dict[str, Any]:
        membership = current_membership(self.request)
        return {
            "tenant": membership.tenant,
            "created_by": membership.user,
        }

    def perform_create(self, serializer: BaseSerializer[M]) -> None:
        defaults = self.entry_defaults()
        if "date" not in serializer.validated_data:
            defaults["date"] = tenant_today(defaults["tenant"])
        serializer.save(**defaults)


class CashDeskPaymentViewSet(CashDeskEntryViewSetMixin[Revenue], viewsets.GenericViewSet[Revenue]):
    """Payments for services and sales of the day: revenue entries of one day."""

    queryset = (
        Revenue.objects.filter(is_whole_month=False)
        .select_related("source", "staff_member", *SALE_RELATED)
        .prefetch_related(*SALE_PREFETCH)
    )
    serializer_class = CashDeskPaymentSerializer


class CashDeskExpenseViewSet(CashDeskEntryViewSetMixin[Expense], viewsets.GenericViewSet[Expense]):
    """Expenses paid in cash from the cash box."""

    queryset = (
        Expense.objects.filter(from_cash_box=True)
        .select_related("category", "staff_member")
        .prefetch_related("attachments")
    )
    serializer_class = CashDeskExpenseSerializer
    parser_classes = [JSONParser, MultiPartParser]

    def entry_defaults(self) -> dict[str, Any]:
        return super().entry_defaults() | {
            "payment_method": PaymentMethod.CASH,
            "from_cash_box": True,
        }

    @extend_schema(
        request={"multipart/form-data": ReceiptUploadSerializer},
        responses={201: ExpenseAttachmentSerializer},
    )
    @action(detail=True, methods=["post"])
    def attachments(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Adds a photo or scan of the receipt."""
        expense = self.get_object()
        upload = ExpenseAttachmentUploadSerializer(
            data={"expense": expense.pk, "file": request.FILES.get("file")},
            context={"request": request},
        )
        upload.is_valid(raise_exception=True)
        membership = current_membership(request)
        attachment = upload.save(tenant=membership.tenant, created_by=membership.user)
        data = ExpenseAttachmentSerializer(attachment, context={"request": request}).data
        return Response(data, status=status.HTTP_201_CREATED)


class CashDayCloseSerializer(CashDeskModelSerializer[CashDayClose]):
    opening_cash = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=ZERO,
        required=False,
        help_text="Only at the very first close; later it comes from the last close. A first day "
        "that was reopened keeps its amount when this is not sent.",
    )
    difference = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
        help_text="Counted minus expected cash; below zero cash is missing.",
    )
    taken_out = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
        help_text="Counted cash minus the cash left for the next day.",
    )

    class Meta:
        model = CashDayClose
        fields = [
            "id",
            "date",
            "opening_cash",
            "expected_cash",
            "counted_cash",
            "left_cash",
            "difference",
            "taken_out",
            "staff_member",
            "staff_member_name",
            "note",
            "is_archived",
            "created_at",
        ]
        read_only_fields = ["expected_cash", "is_archived", "created_at"]
        extra_kwargs = {
            "date": {"required": False, "help_text": "Today when not sent."},
            "expected_cash": {
                "help_text": "Cash at the start of the day plus the day's cash payments minus "
                "the expenses paid from the cash box, at the time of closing."
            },
            "left_cash": {"required": True, "help_text": "At most the counted cash."},
            "staff_member": {"help_text": "Who counted the cash box."},
            "is_archived": {"help_text": "The day was reopened."},
        }

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        tenant = self.membership().tenant
        day = attrs.setdefault("date", tenant_today(tenant))
        if active_closes(tenant).filter(date=day).exists():
            raise serializers.ValidationError({"date": _("This day is already closed.")})
        if attrs["left_cash"] > attrs["counted_cash"]:
            raise serializers.ValidationError(
                {"left_cash": _("You cannot leave more cash than you counted.")}
            )
        opening = opening_cash(tenant, day)
        if opening is None and "opening_cash" not in attrs:
            typed = typed_opening_cash(tenant, day)
            if typed is not None:
                attrs["opening_cash"] = typed
        if opening is None and "opening_cash" not in attrs:
            raise serializers.ValidationError(
                {"opening_cash": _("Enter the cash that was in the box when the day started.")}
            )
        if opening is not None:
            if "opening_cash" in attrs:
                raise serializers.ValidationError(
                    {
                        "opening_cash": _(
                            "The cash at the start of the day comes from the last close."
                        )
                    }
                )
            attrs["opening_cash"] = opening
        attrs["expected_cash"] = attrs["opening_cash"] + cash_change(tenant, date=day)
        return attrs


class CashDayCloseFilter(filters.FilterSet):  # type: ignore[misc]
    date = filters.DateFromToRangeFilter()
    is_archived = filters.BooleanFilter()

    class Meta:
        model = CashDayClose
        fields: list[str] = []


class CashDayCloseViewSet(
    TenantScopedViewSetMixin[CashDayClose],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[CashDayClose],
):
    """Closes of cash desk days, newest first. ``POST`` closes a day (``cash_desk``); the
    list needs ``view_finance``; ``reopen`` needs ``manage_finance``."""

    queryset = CashDayClose.objects.select_related("staff_member")
    serializer_class = CashDayCloseSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = CashDayCloseFilter

    def get_permissions(self) -> list[BasePermission]:
        needed = {"create": Perm.CASH_DESK, "reopen": Perm.MANAGE_FINANCE}
        return [IsAuthenticated(), HasPerm(needed.get(self.action or "", Perm.VIEW_FINANCE))()]

    def perform_create(self, serializer: BaseSerializer[CashDayClose]) -> None:
        membership = current_membership(self.request)
        serializer.save(tenant=membership.tenant, created_by=membership.user)

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post"])
    def reopen(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Reopens the day: the close is archived and the day's entries can change again."""
        close = self.get_object()
        if not close.is_archived:
            close.is_archived = True
            close.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CashDeskDayQuerySerializer(serializers.Serializer[None]):
    date = serializers.DateField(required=False, help_text="Today when not sent.")


class CashDeskMethodTotalsSerializer(serializers.Serializer[dict[str, Any]]):
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices)
    count = serializers.IntegerField()
    gross_total = serializers.DecimalField(max_digits=12, decimal_places=2)


class CashDeskDaySerializer(serializers.Serializer[dict[str, Any]]):
    date = serializers.DateField()
    editable = serializers.BooleanField(
        help_text="The person may change the day's entries and close the day."
    )
    close = CashDayCloseSerializer(allow_null=True, help_text="Set when the day is closed.")
    opening_cash = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        allow_null=True,
        help_text="Cash in the box when the day started; null before the first close.",
    )
    opening_cash_editable = serializers.BooleanField(
        help_text="No earlier close says the opening cash, so it is typed when closing the day."
    )
    expected_cash = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        allow_null=True,
        help_text="Opening cash plus the cash change; null when the opening cash is unknown.",
    )
    payments = CashDeskPaymentSerializer(many=True)
    expenses = CashDeskExpenseSerializer(many=True)
    payments_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    payment_methods = CashDeskMethodTotalsSerializer(
        many=True, help_text="Payments per payment method, in the order of the methods."
    )
    expenses_total = serializers.DecimalField(max_digits=12, decimal_places=2)
    cash_change = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Cash payments minus expenses paid from the cash box.",
    )
    visits_to_close = serializers.IntegerField(
        help_text="Visits of the day that have started and are not checked out, of the whole team."
    )
    visits_ahead = serializers.IntegerField(
        help_text="Visits of the day still to come; once the day is closed they cannot be "
        "checked out."
    )


class CashDeskOptionSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    name = serializers.CharField()


class CashDeskCategoryOptionSerializer(CashDeskOptionSerializer):
    group_name = serializers.CharField(source="group.name")


class CashDeskOptionsSerializer(serializers.Serializer[dict[str, Any]]):
    sources = CashDeskOptionSerializer(many=True, help_text="Active revenue sources.")
    categories = CashDeskCategoryOptionSerializer(
        many=True, help_text="Categories available at the cash desk."
    )
    people = CashDeskOptionSerializer(many=True, help_text="Active staff members.")


class CashDeskViewSet(viewsets.ViewSet):
    permission_classes = CASH_DESK_PERMISSIONS

    @extend_schema(parameters=[CashDeskDayQuerySerializer], responses=CashDeskDaySerializer)
    @action(detail=False, methods=["get"])
    def day(self, request: Request) -> Response:
        """The payments and cash box expenses of one day, with their totals."""
        query = CashDeskDayQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        membership = current_membership(request)
        tenant = membership.tenant
        day: date = query.validated_data.get("date") or tenant_today(tenant)
        if not may_see_day(membership, day):
            raise PermissionDenied(_("At the cash desk you can only see today."))

        payments = list(
            Revenue.objects.for_tenant(tenant)
            .filter(date=day, is_whole_month=False, is_archived=False)
            .select_related("source", "staff_member", *SALE_RELATED)
            .prefetch_related(*SALE_PREFETCH)
            .order_by("created_at", "pk")
        )
        expenses = list(
            Expense.objects.for_tenant(tenant)
            .filter(date=day, from_cash_box=True, is_archived=False)
            .select_related("category", "staff_member")
            .prefetch_related("attachments")
            .order_by("created_at", "pk")
        )
        by_method: dict[str, dict[str, Any]] = {}
        for payment in payments:
            if payment.payment_method:
                row = by_method.setdefault(
                    payment.payment_method,
                    {"payment_method": payment.payment_method, "count": 0, "gross_total": ZERO},
                )
                row["count"] += 1
                row["gross_total"] += payment.gross_amount
        cash = by_method.get(PaymentMethod.CASH, {}).get("gross_total", ZERO)
        expenses_total = sum((expense.gross_amount for expense in expenses), ZERO)
        close = active_closes(tenant).filter(date=day).select_related("staff_member").first()
        opening = close.opening_cash if close else opening_cash(tenant, day)
        opening_editable = opening is None
        if opening is None:
            opening = typed_opening_cash(tenant, day)
        visits_to_close, visits_ahead = open_visits(tenant, day)
        context = {"request": request}
        data = {
            "date": day,
            "editable": close is None and may_change_day(membership, day),
            "close": close,
            "opening_cash": opening,
            "opening_cash_editable": opening_editable,
            "expected_cash": None if opening is None else opening + cash - expenses_total,
            "payments": payments,
            "expenses": expenses,
            "payments_total": sum((payment.gross_amount for payment in payments), ZERO),
            "payment_methods": [by_method[m] for m in PaymentMethod if m in by_method],
            "expenses_total": expenses_total,
            "cash_change": cash - expenses_total,
            "visits_to_close": visits_to_close,
            "visits_ahead": visits_ahead,
        }
        return Response(CashDeskDaySerializer(data, context=context).data)

    @extend_schema(responses=CashDeskOptionsSerializer)
    @action(detail=False, methods=["get"], url_path="form-options")
    def form_options(self, request: Request) -> Response:
        """What the cash desk forms offer to choose from."""
        tenant = current_membership(request).tenant
        categories = [
            category
            for category in ExpenseCategory.objects.for_tenant(tenant)
            .filter(at_cash_desk=True)
            .select_related("group")
            .order_by("group__position", "group__pk", "position", "pk")
            if category.is_selectable
        ]
        data = {
            "sources": RevenueSource.objects.for_tenant(tenant).filter(is_archived=False),
            "categories": categories,
            "people": [
                {"id": person.pk, "name": str(person)}
                for person in StaffMember.objects.for_tenant(tenant).filter(is_active=True)
            ],
        }
        return Response(CashDeskOptionsSerializer(data).data)
