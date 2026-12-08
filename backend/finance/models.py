from typing import ClassVar

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from core.models import TenantScopedModel


class SystemGroup(models.TextChoices):
    STAFF = "staff", _("Staff costs")


class OrderedModel(TenantScopedModel):
    """Items people put in order by hand and archive instead of deleting (see ``ordering.py``)."""

    position = models.PositiveIntegerField(_("position"), default=0)
    is_archived = models.BooleanField(_("archived"), default=False)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("position",)

    class Meta:
        abstract = True


class ExpenseGroup(OrderedModel):
    """The upper level of expense categories, e.g. "Utrzymanie lokalu"."""

    name = models.CharField(_("name"), max_length=100)
    # Set for groups the app fills itself: people cannot archive them or add categories by hand.
    system_key = models.CharField(
        _("system key"), max_length=20, choices=SystemGroup.choices, blank=True, default=""
    )

    history_hidden_fields = ("position", "system_key")

    class Meta:
        verbose_name = _("expense group")
        verbose_name_plural = _("expense groups")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant", Lower("name"), name="finance_expensegroup_unique_name"
            ),
            models.UniqueConstraint(
                fields=["tenant", "system_key"],
                condition=~Q(system_key=""),
                name="finance_expensegroup_unique_system_key",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_system(self) -> bool:
        return bool(self.system_key)


class ExpenseCategory(OrderedModel):
    """The lower level, e.g. "Czynsz za wynajem"."""

    group = models.ForeignKey(
        ExpenseGroup, on_delete=models.PROTECT, related_name="categories", verbose_name=_("group")
    )
    name = models.CharField(_("name"), max_length=100)

    class Meta:
        verbose_name = _("expense category")
        verbose_name_plural = _("expense categories")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                "group", Lower("name"), name="finance_expensecategory_unique_name"
            ),
        ]

    def __str__(self) -> str:
        return self.name
