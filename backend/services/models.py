from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import OrderedModel, TenantScopedModel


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
