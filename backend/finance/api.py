"""Expense groups and categories (FIN-1). Reading needs view_finance, changes manage_finance."""

from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Perm
from core.permissions import HasPerm, current_membership

from .models import ExpenseCategory, ExpenseGroup, OrderedModel
from .ordering import move, next_position

FINANCE_PERMISSIONS: list[type[BasePermission]] = [
    IsAuthenticated,
    HasPerm(Perm.VIEW_FINANCE, write=Perm.MANAGE_FINANCE),
]


class ExpenseCategorySerializer(TenantScopedModelSerializer[ExpenseCategory]):
    class Meta:
        model = ExpenseCategory
        fields = ["id", "group", "name", "position", "is_archived", "at_cash_desk"]
        read_only_fields = ["position"]
        extra_kwargs = {
            "at_cash_desk": {
                "help_text": "The front desk may record expenses of this category at the cash desk."
            },
        }

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        group: ExpenseGroup = attrs.get("group") or self.instance.group  # type: ignore[union-attr]
        if group.is_system:
            raise serializers.ValidationError(
                {"group": _("The categories of this group are filled in automatically.")}
            )
        name = attrs.get("name")
        if name is not None:
            same_name = group.categories.filter(name__iexact=name)
            if self.instance is not None:
                same_name = same_name.exclude(pk=self.instance.pk)
            if same_name.exists():
                raise serializers.ValidationError(
                    {"name": _("This group already has a category with this name.")}
                )
        return attrs


class ExpenseGroupSerializer(TenantScopedModelSerializer[ExpenseGroup]):
    categories = ExpenseCategorySerializer(many=True, read_only=True)
    is_system = serializers.BooleanField(
        read_only=True, help_text="Filled in by the app: cannot be archived or get categories."
    )

    class Meta:
        model = ExpenseGroup
        fields = ["id", "name", "position", "is_archived", "is_system", "categories"]
        read_only_fields = ["position"]

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = ExpenseGroup.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A group with this name already exists."))
        return name

    def validate_is_archived(self, is_archived: bool) -> bool:
        if is_archived and self.instance is not None and self.instance.is_system:
            raise serializers.ValidationError(
                _("This group is filled in automatically and cannot be archived.")
            )
        return is_archived


class MoveSerializer(serializers.Serializer[None]):
    direction = serializers.ChoiceField(choices=[("up", "Up"), ("down", "Down")])


class OrderedViewSetMixin[M: OrderedModel](GenericAPIView[M]):
    @extend_schema(request=MoveSerializer, responses={204: None})
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Moves the item up or down among the items shown with it (see ``ordering.move``)."""
        item = self.get_object()
        data = MoveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        move(item, self.siblings(item), data.validated_data["direction"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    def siblings(self, item: M) -> QuerySet[M]:
        """The items the order is kept among."""
        raise NotImplementedError


class ExpenseGroupViewSet(
    TenantScopedViewSetMixin[ExpenseGroup],
    HistoryViewSetMixin[ExpenseGroup],
    PartialUpdateMixin[ExpenseGroup],
    OrderedViewSetMixin[ExpenseGroup],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ExpenseGroup],
):
    """Groups with their categories, in the order people set. Archived, never deleted."""

    queryset = ExpenseGroup.objects.prefetch_related("categories")
    serializer_class = ExpenseGroupSerializer
    permission_classes = FINANCE_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[ExpenseGroup]) -> None:
        tenant = current_membership(self.request).tenant
        siblings = ExpenseGroup.objects.for_tenant(tenant)
        serializer.save(tenant=tenant, position=next_position(siblings))

    def siblings(self, item: ExpenseGroup) -> QuerySet[ExpenseGroup]:
        return ExpenseGroup.objects.for_tenant(item.tenant)


class ExpenseCategoryViewSet(
    TenantScopedViewSetMixin[ExpenseCategory],
    HistoryViewSetMixin[ExpenseCategory],
    PartialUpdateMixin[ExpenseCategory],
    OrderedViewSetMixin[ExpenseCategory],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ExpenseCategory],
):
    """A category moved to another group goes to the end of that group."""

    queryset = ExpenseCategory.objects.select_related("group")
    serializer_class = ExpenseCategorySerializer
    permission_classes = FINANCE_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[ExpenseCategory]) -> None:
        group: ExpenseGroup = serializer.validated_data["group"]
        serializer.save(tenant=group.tenant, position=next_position(group.categories.all()))

    def perform_update(self, serializer: BaseSerializer[ExpenseCategory]) -> None:
        group: ExpenseGroup | None = serializer.validated_data.get("group")
        if (
            group is not None
            and serializer.instance is not None
            and group != serializer.instance.group
        ):
            serializer.save(position=next_position(group.categories.all()))
        else:
            serializer.save()

    def siblings(self, item: ExpenseCategory) -> QuerySet[ExpenseCategory]:
        return item.group.categories.all()
