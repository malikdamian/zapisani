"""Consent forms and treatment records (DECISIONS.md, "Consent forms and treatment records")."""

from typing import Any

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import TenantScopedModel, User
from services.models import Service


class TreatmentSettings(TenantScopedModel):
    """The salon's settings for forms and records; a business has at most one row."""

    # Counted from the client's last visit.
    retention_years = models.PositiveSmallIntegerField(
        _("forms and records are kept for (years)"),
        default=6,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )

    class Meta:
        verbose_name = _("treatment settings")
        verbose_name_plural = _("treatment settings")
        constraints = [
            models.UniqueConstraint(fields=["tenant"], name="treatments_settings_one_per_tenant"),
        ]

    def __str__(self) -> str:
        return str(self._meta.verbose_name)


class FormKind(models.TextChoices):
    # The start of every consent form; a business has one.
    COMMON = "common", pgettext_lazy("form", "Common part")
    CONSENT = "consent", pgettext_lazy("form", "Consent form")
    RECORD = "record", pgettext_lazy("form", "Treatment record")


class FormTemplate(TenantScopedModel):
    """A form the salon edits itself. Its content is in the versions (ADR 013)."""

    kind = models.CharField(_("kind"), max_length=10, choices=FormKind.choices)
    name = models.CharField(_("name"), max_length=200)
    # A service has at most one active template of each kind (``templates.check_services``).
    services = models.ManyToManyField(
        Service, related_name="form_templates", blank=True, verbose_name=_("services")
    )
    # Until someone approves the content.
    is_example = models.BooleanField(_("example"), default=False)
    # Which example it came from, so loading the examples again does not add it twice.
    example_key = models.CharField(_("example code"), max_length=50, blank=True, default="")
    is_archived = models.BooleanField(pgettext_lazy("form", "archived"), default=False)

    history_hidden_fields = ("example_key",)

    class Meta:
        verbose_name = _("form template")
        verbose_name_plural = _("form templates")
        ordering = ["kind", Lower("name"), "pk"]
        constraints = [
            models.UniqueConstraint(
                "tenant",
                "kind",
                Lower("name"),
                condition=Q(is_archived=False),
                name="treatments_template_unique_active_name",
            ),
            models.UniqueConstraint(
                fields=["tenant"],
                condition=Q(kind=FormKind.COMMON),
                name="treatments_template_one_common",
            ),
            models.UniqueConstraint(
                fields=["tenant", "example_key"],
                condition=~Q(example_key=""),
                name="treatments_template_unique_example",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class FormVersion(TenantScopedModel):
    """The content of a template. Without a number it is the draft; a published one never
    changes, because signed forms point to it."""

    template = models.ForeignKey(
        FormTemplate,
        on_delete=models.PROTECT,
        related_name="versions",
        verbose_name=_("form template"),
    )
    number = models.PositiveIntegerField(_("version"), null=True, blank=True)
    # Checked by ``blocks.clean_blocks``.
    blocks = models.JSONField(_("content"), default=list)
    published_at = models.DateTimeField(_("approved at"), null=True, blank=True)
    published_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("approved by"),
    )

    class Meta:
        verbose_name = _("form version")
        verbose_name_plural = _("form versions")
        ordering = ["template", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "number"], name="treatments_version_unique_number"
            ),
            models.UniqueConstraint(
                fields=["template"],
                condition=Q(number__isnull=True),
                name="treatments_version_one_draft",
            ),
            models.CheckConstraint(
                condition=Q(number__isnull=True, published_at__isnull=True)
                | Q(number__gte=1, published_at__isnull=False),
                name="treatments_version_number_when_published",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.template}, {self.number or _('draft')}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if (
            self.pk is not None
            and FormVersion.objects.filter(pk=self.pk, number__isnull=False).exists()
        ):
            raise ValueError("A published version cannot be changed.")
        super().save(*args, **kwargs)
