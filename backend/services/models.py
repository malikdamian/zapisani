from decimal import Decimal
from typing import ClassVar

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils.translation import gettext, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from core.history import Change
from core.models import OrderedModel, TenantScopedModel

MAX_RETURN_WEEKS = 52


class ResourceType(OrderedModel):
    """A kind of station, e.g. "Manicure". Its units are the ``Resource`` rows."""

    name = models.CharField(_("name"), max_length=100)
    is_archived = models.BooleanField(pgettext_lazy("station type", "archived"), default=False)

    class Meta:
        verbose_name = _("station type")
        verbose_name_plural = _("station types")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant", Lower("name"), name="services_resourcetype_unique_name"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def active_units(self) -> list[Resource]:
        # Filtered in Python, so a list of types with prefetched units needs no query per type.
        return [unit for unit in self.units.all() if not unit.is_archived]

    @property
    def unit_count(self) -> int:
        return len(self.active_units)

    @property
    def active_services(self) -> list[Service]:
        # Filtered in Python like the units, for a list with prefetched services.
        return [service for service in self.services.all() if not service.is_archived]


class Resource(TenantScopedModel):
    """One station a booking can take, e.g. "Manicure 2" (ADR 003). Archived, never deleted."""

    resource_type = models.ForeignKey(
        ResourceType,
        on_delete=models.PROTECT,
        related_name="units",
        verbose_name=_("station type"),
    )
    name = models.CharField(_("name"), max_length=100)
    is_archived = models.BooleanField(pgettext_lazy("station", "archived"), default=False)

    class Meta:
        verbose_name = _("station")
        verbose_name_plural = _("stations")
        ordering = ["resource_type__position", "resource_type", "pk"]
        constraints = [
            models.UniqueConstraint(
                "resource_type",
                Lower("name"),
                condition=Q(is_archived=False),
                name="services_resource_unique_active_name",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class ServiceVatRate(models.TextChoices):
    RATE_23 = "23", "23%"
    RATE_8 = "8", "8%"


class ServiceCategory(OrderedModel):
    """A group of the price list, e.g. "Manicure hybrydowy"."""

    name = models.CharField(_("name"), max_length=100)
    is_archived = models.BooleanField(pgettext_lazy("service category", "archived"), default=False)

    class Meta:
        verbose_name = _("service category")
        verbose_name_plural = _("service categories")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant", Lower("name"), name="services_servicecategory_unique_name"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Service(OrderedModel):
    """One item of the price list. Archived, never deleted: visits and reports keep it."""

    category = models.ForeignKey(
        ServiceCategory,
        on_delete=models.PROTECT,
        related_name="services",
        verbose_name=_("category"),
    )
    name = models.CharField(_("name"), max_length=200)
    # Empty when the length is chosen at booking.
    duration_minutes = models.PositiveSmallIntegerField(
        _("duration (minutes)"), null=True, blank=True
    )
    price = models.DecimalField(_("price"), max_digits=8, decimal_places=2, default=Decimal(0))
    # Set for a price range, e.g. 150-250 zł.
    price_max = models.DecimalField(
        _("highest price"), max_digits=8, decimal_places=2, null=True, blank=True
    )
    vat_rate = models.CharField(
        _("VAT rate"),
        max_length=5,
        choices=ServiceVatRate.choices,
        default=ServiceVatRate.RATE_23,
    )
    resource_type = models.ForeignKey(
        ResourceType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="services",
        verbose_name=_("station type"),
    )
    description = models.TextField(_("description"), blank=True, default="")
    # After how many weeks the client should come back; empty when there is no rule.
    return_weeks = models.PositiveSmallIntegerField(
        _("next visit after (weeks)"), null=True, blank=True
    )
    # Stored now, used by online booking in Phase 2.
    is_online_bookable = models.BooleanField(_("available online"), default=False)
    # The form itself is a FormTemplate of the treatments app.
    requires_consent = models.BooleanField(_("requires consent"), default=False)
    # The code of the service in Beautymanago; a second import updates the service by it.
    external_id = models.CharField(_("external code"), max_length=50, blank=True, default="")
    is_archived = models.BooleanField(pgettext_lazy("service", "archived"), default=False)

    history_hidden_fields = ("position", "external_id")

    class Meta:
        verbose_name = _("service")
        verbose_name_plural = _("services")
        ordering = ["category__position", "category", "position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "category",
                Lower("name"),
                condition=Q(is_archived=False),
                name="services_service_unique_active_name",
            ),
            models.UniqueConstraint(
                fields=["tenant", "external_id"],
                condition=~Q(external_id=""),
                name="services_service_unique_external_id",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0), name="services_service_price_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(price_max__isnull=True) | Q(price_max__gt=F("price")),
                name="services_service_price_max_above_price",
            ),
            models.CheckConstraint(
                condition=Q(duration_minutes__isnull=True) | Q(duration_minutes__gt=0),
                name="services_service_duration_positive",
            ),
            models.CheckConstraint(
                condition=Q(return_weeks__isnull=True)
                | Q(return_weeks__gte=1, return_weeks__lte=MAX_RETURN_WEEKS),
                name="services_service_return_weeks_in_a_year",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class AddOn(OrderedModel):
    """An extra to a service, e.g. an LED lamp (ADR 015). It never stands alone in a visit."""

    name = models.CharField(_("name"), max_length=200)
    price = models.DecimalField(_("price"), max_digits=8, decimal_places=2)
    # 0 when it does not make the visit longer.
    extra_minutes = models.PositiveSmallIntegerField(_("extra minutes"), default=0)
    vat_rate = models.CharField(
        _("VAT rate"),
        max_length=5,
        choices=ServiceVatRate.choices,
        default=ServiceVatRate.RATE_23,
    )
    services = models.ManyToManyField(Service, related_name="add_ons", verbose_name=_("services"))
    is_archived = models.BooleanField(pgettext_lazy("add-on", "archived"), default=False)

    # Read by django-simple-history: a change of the services is a history row too.
    _history_m2m_fields: ClassVar[tuple[str, ...]] = ("services",)

    class Meta:
        verbose_name = _("add-on")
        verbose_name_plural = _("add-ons")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant",
                Lower("name"),
                condition=Q(is_archived=False),
                name="services_addon_unique_active_name",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0), name="services_addon_price_not_negative"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def history_custom_changes(cls, old: AddOn | None, new: AddOn) -> list[Change]:
        before = _services_then(old) if old else {}
        after = _services_then(new)
        changes = []
        for name, label, services in [
            ("services_added", gettext("Services added"), after.keys() - before.keys()),
            ("services_removed", gettext("Services removed"), before.keys() - after.keys()),
        ]:
            if services:
                names = sorted((before | after)[service] for service in services)
                changes.append(Change(name, label, None, ", ".join(names)))
        return changes


def _services_then(version: AddOn) -> dict[int, str]:
    """The services in one version of the history, by id."""
    rows = version._history.services.select_related("service")  # type: ignore[attr-defined]
    return {row.service_id: row.service.name for row in rows}
