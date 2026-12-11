"""Commission rates (SVC-5). Only people with manage_staff and view_all_earnings see or set
them; no other endpoint returns rates."""

from decimal import Decimal
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from core.api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from core.models import Perm
from core.permissions import HasPerm, current_membership

from .commission import set_category_rate, set_rate
from .models import CommissionRate

PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.MANAGE_STAFF, Perm.VIEW_ALL_EARNINGS),
]


class CommissionRateSerializer(TenantScopedModelSerializer[CommissionRate]):
    rate = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal(0),
        max_value=Decimal(100),
        allow_null=True,
        help_text="Percent. Empty for a category or a service that follows the broader rate again.",
    )
    whole_category = serializers.BooleanField(
        default=False,
        write_only=True,
        help_text="With a category: the own rates of its services end on this date.",
    )

    class Meta:
        model = CommissionRate
        fields = [
            "id",
            "staff_member",
            "category",
            "service",
            "rate",
            "valid_from",
            "whole_category",
        ]
        # A rate of a day that already has one changes that row (see ``set_rate``).
        validators: list[Any] = []

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        category, service = attrs.get("category"), attrs.get("service")
        if category and service:
            raise serializers.ValidationError(
                {"service": [_("Choose a category or a service, not both.")]}
            )
        if attrs["rate"] is None and not (category or service):
            raise serializers.ValidationError({"rate": [_("Enter the person's default rate.")]})
        if attrs["whole_category"] and not category:
            raise serializers.ValidationError({"category": [_("Choose the category.")]})
        return attrs


@extend_schema_view(
    list=extend_schema(
        parameters=[OpenApiParameter("staff_member", int, description="Only this person's rates.")]
    )
)
class CommissionRateViewSet(
    TenantScopedViewSetMixin[CommissionRate],
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[CommissionRate],
):
    """Every rate row of the people, by person, target and date. Rows are added from a date and
    never removed, so the past keeps its rates."""

    queryset = CommissionRate.objects.all()
    serializer_class = CommissionRateSerializer
    permission_classes = PERMISSIONS
    pagination_class = None

    def get_queryset(self) -> QuerySet[CommissionRate]:
        rows = super().get_queryset()
        if person := self.request.query_params.get("staff_member"):
            if not person.isdigit():
                raise serializers.ValidationError({"staff_member": [_("Enter a number.")]})
            rows = rows.filter(staff_member_id=int(person))
        return rows

    @extend_schema(responses={200: CommissionRateSerializer, 201: CommissionRateSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Sets a rate from a date. A row of the same person, target and date is changed (200)
        instead of added (201)."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        tenant = current_membership(request).tenant
        if data["whole_category"]:
            row, created = set_category_rate(
                tenant, data["staff_member"], data["category"], data["rate"], data["valid_from"]
            )
        else:
            row, created = set_rate(
                tenant,
                data["staff_member"],
                data["rate"],
                data["valid_from"],
                category=data.get("category"),
                service=data.get("service"),
            )
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(self.get_serializer(row).data, status=code)
