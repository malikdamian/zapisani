"""Service categories and services: the price list (SVC-2).

Every member reads (staff need the price list to book); changes need manage_services.
"""

from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import QuerySet, TextChoices
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.api import (
    HistoryViewSetMixin,
    OrderedViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedSerializer,
    TenantScopedViewSetMixin,
)
from core.ordering import next_position
from core.permissions import current_membership

from .models import MAX_RETURN_WEEKS, ResourceType, Service, ServiceCategory, ServiceVatRate
from .package_vat import check_package_vat
from .stations_api import STATION_PERMISSIONS

DURATION_STEP = 5
MAX_DURATION = 600


class ServiceSerializer(TenantScopedModelSerializer[Service]):
    class Meta:
        model = Service
        fields = [
            "id",
            "category",
            "name",
            "duration_minutes",
            "price",
            "price_max",
            "vat_rate",
            "resource_type",
            "return_weeks",
            "description",
            "is_online_bookable",
            "requires_consent",
            "external_id",
            "position",
            "is_archived",
        ]
        read_only_fields = ["external_id", "position"]
        extra_kwargs = {
            "duration_minutes": {
                "min_value": DURATION_STEP,
                "max_value": MAX_DURATION,
                "help_text": "In steps of 5 minutes; empty when the length is chosen at booking.",
            },
            "price": {"required": True, "min_value": Decimal(0)},
            "price_max": {
                "min_value": Decimal(0),
                "help_text": "Set for a price range such as 150-250 zł; higher than the price.",
            },
            "resource_type": {"help_text": "The station type the service needs, if any."},
            "return_weeks": {
                "min_value": 1,
                "max_value": MAX_RETURN_WEEKS,
                "help_text": "Weeks until the client should come back; empty: no interval.",
            },
            "is_online_bookable": {
                "help_text": "Clients can book it on the public page, if it has a length."
            },
            "requires_consent": {"help_text": "The client signs a consent form."},
            "external_id": {"help_text": "The code of the service in Beautymanago."},
        }

    def validate_duration_minutes(self, duration: int | None) -> int | None:
        if duration is not None and duration % DURATION_STEP:
            raise serializers.ValidationError(_("Enter the length in steps of 5 minutes."))
        return duration

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        service = self.instance

        def value(field: str) -> Any:
            return attrs[field] if field in attrs else getattr(service, field, None)

        category: ServiceCategory = value("category")
        moved = service is None or category.pk != service.category_id
        if moved and category.is_archived:
            raise serializers.ValidationError({"category": _("This category is archived.")})
        station_type = attrs.get("resource_type")
        changed_station = service is None or service.resource_type_id != getattr(
            station_type, "pk", None
        )
        if station_type is not None and station_type.is_archived and changed_station:
            raise serializers.ValidationError(
                {"resource_type": _("This station type is archived.")}
            )
        price, price_max = value("price"), value("price_max")
        if price is not None and price_max is not None and price_max <= price:
            raise serializers.ValidationError(
                {"price_max": _("The highest price must be higher than the price.")}
            )
        if not value("is_archived"):
            same_name = category.services.filter(is_archived=False, name__iexact=value("name"))
            if service is not None:
                same_name = same_name.exclude(pk=service.pk)
            if same_name.exists():
                raise serializers.ValidationError(
                    {"name": _("This category already has a service with this name.")}
                )
        return attrs


class ServiceCategorySerializer(TenantScopedModelSerializer[ServiceCategory]):
    services = ServiceSerializer(many=True, read_only=True, help_text="Archived ones too.")

    class Meta:
        model = ServiceCategory
        fields = ["id", "name", "position", "is_archived", "services"]
        read_only_fields = ["position"]

    def validate_name(self, name: str) -> str:
        tenant = current_membership(self.context["request"]).tenant
        same_name = ServiceCategory.objects.for_tenant(tenant).filter(name__iexact=name)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(_("A category with this name already exists."))
        return name

    def validate_is_archived(self, is_archived: bool) -> bool:
        category = self.instance
        if (
            is_archived
            and category is not None
            and not category.is_archived
            and category.services.filter(is_archived=False).exists()
        ):
            raise serializers.ValidationError(
                _(
                    "This category has active services. Archive them with the category "
                    "or move them to another category."
                )
            )
        return is_archived


class ArchivedCategoryServices(TextChoices):
    ARCHIVE = "archive", "Archive them with the category"
    MOVE = "move", "Move them to another category"


class CategoryArchiveSerializer(serializers.Serializer[None]):
    services = serializers.ChoiceField(
        choices=ArchivedCategoryServices.choices,
        help_text="What happens to the active services of the category.",
    )
    category = serializers.IntegerField(
        required=False, help_text="The category the services move to, for `move`."
    )


class ServiceCategoryViewSet(
    TenantScopedViewSetMixin[ServiceCategory],
    HistoryViewSetMixin[ServiceCategory],
    PartialUpdateMixin[ServiceCategory],
    OrderedViewSetMixin[ServiceCategory],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[ServiceCategory],
):
    """Categories with their services, in the order people set. Archived, never deleted."""

    queryset = ServiceCategory.objects.prefetch_related("services")
    serializer_class = ServiceCategorySerializer
    permission_classes = STATION_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[ServiceCategory]) -> None:
        tenant = current_membership(self.request).tenant
        siblings = ServiceCategory.objects.for_tenant(tenant)
        serializer.save(tenant=tenant, position=next_position(siblings))

    def siblings(self, item: ServiceCategory) -> QuerySet[ServiceCategory]:
        return ServiceCategory.objects.for_tenant(item.tenant)

    @extend_schema(request=CategoryArchiveSerializer, responses=ServiceCategorySerializer)
    @action(detail=True, methods=["post"])
    def archive(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Archives the category with its active services, or moves them to another category
        first (to its end, in their order)."""
        category = self.get_object()
        data = CategoryArchiveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services = list(category.services.filter(is_archived=False).order_by("position", "pk"))
        with transaction.atomic():
            if data.validated_data["services"] == ArchivedCategoryServices.MOVE:
                target = self._target(category, data.validated_data.get("category"), services)
                position = next_position(target.services.all())
                for offset, service in enumerate(services):
                    service.category = target
                    service.position = position + offset
                    service.save()
            else:
                for service in services:
                    service.is_archived = True
                    service.save()
            category.is_archived = True
            category.save()
        category = self.get_queryset().get(pk=category.pk)
        return Response(self.get_serializer(category).data)

    def _target(
        self, category: ServiceCategory, target_id: int | None, services: list[Service]
    ) -> ServiceCategory:
        target = (
            None
            if target_id is None
            else ServiceCategory.objects.for_tenant(category.tenant)
            .filter(pk=target_id, is_archived=False)
            .exclude(pk=category.pk)
            .first()
        )
        # Raised outside a serializer, so the messages are wrapped in lists here.
        if target is None:
            raise serializers.ValidationError(
                {"category": [_("Choose another active category for the services.")]}
            )
        names = {service.name.lower() for service in services}
        taken = sorted(
            service.name
            for service in target.services.filter(is_archived=False)
            if service.name.lower() in names
        )
        if taken:
            message = _("This category already has services named: %(names)s.") % {
                "names": ", ".join(taken)
            }
            raise serializers.ValidationError({"category": [message]})
        return target


MAX_BULK = 500
BULK_FIELDS = (
    "vat_rate",
    "requires_consent",
    "resource_type",
    "return_weeks",
    "is_online_bookable",
)


class ServiceBulkSerializer(TenantScopedSerializer[None]):
    """Only the fields that are sent change."""

    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=MAX_BULK)
    vat_rate = serializers.ChoiceField(choices=ServiceVatRate.choices, required=False)
    requires_consent = serializers.BooleanField(required=False)
    resource_type = serializers.PrimaryKeyRelatedField(
        queryset=ResourceType.objects.all(),
        required=False,
        allow_null=True,
        help_text="Null: the services need no station.",
    )
    return_weeks = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=MAX_RETURN_WEEKS,
        help_text="Null: the services have no return interval.",
    )
    is_online_bookable = serializers.BooleanField(required=False)

    def validate_resource_type(self, station_type: ResourceType | None) -> ResourceType | None:
        if station_type is not None and station_type.is_archived:
            raise serializers.ValidationError(_("This station type is archived."))
        return station_type

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not any(field in attrs for field in BULK_FIELDS):
            raise serializers.ValidationError(_("Choose what to change."))
        return attrs


class ServiceViewSet(
    TenantScopedViewSetMixin[Service],
    HistoryViewSetMixin[Service],
    PartialUpdateMixin[Service],
    OrderedViewSetMixin[Service],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Service],
):
    """Services of every category. A service moved to another category goes to its end."""

    queryset = Service.objects.select_related("category")
    serializer_class = ServiceSerializer
    permission_classes = STATION_PERMISSIONS

    def perform_create(self, serializer: BaseSerializer[Service]) -> None:
        category: ServiceCategory = serializer.validated_data["category"]
        serializer.save(tenant=category.tenant, position=next_position(category.services.all()))

    def perform_update(self, serializer: BaseSerializer[Service]) -> None:
        category: ServiceCategory | None = serializer.validated_data.get("category")
        service = serializer.instance
        with transaction.atomic():
            if category is not None and service is not None and category.pk != service.category_id:
                service = serializer.save(position=next_position(category.services.all()))
            else:
                service = serializer.save()
            if "vat_rate" in serializer.validated_data:
                check_package_vat(service.tenant, [service.pk], "vat_rate")

    def siblings(self, item: Service) -> QuerySet[Service]:
        return item.category.services.all()

    @extend_schema(request=ServiceBulkSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def bulk(self, request: Request) -> Response:
        """Sets the VAT rate, the consent, the station type, the return interval or online
        booking of many services: all of them or none (FIX-8). Items already sold keep the VAT
        they were sold with."""
        data = ServiceBulkSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        ids = set(values["ids"])
        changes = {field: values[field] for field in BULK_FIELDS if field in values}
        tenant = current_membership(request).tenant
        with transaction.atomic():
            services = list(
                Service.objects.for_tenant(tenant).filter(pk__in=ids).select_for_update()
            )
            if len(services) != len(ids):
                raise serializers.ValidationError(
                    {"ids": [_("Some of the services do not exist.")]}
                )
            for service in services:
                if all(getattr(service, field) == value for field, value in changes.items()):
                    continue
                for field, value in changes.items():
                    setattr(service, field, value)
                # Saved one by one, so the history of each service records the change.
                service.save()
            if "vat_rate" in changes:
                check_package_vat(tenant, ids, "vat_rate")
        return Response(status=status.HTTP_204_NO_CONTENT)
