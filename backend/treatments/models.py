"""Consent forms and treatment records (DECISIONS.md, "Consent forms and treatment records")."""

import uuid
from typing import Any, ClassVar, Self

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from bookings.models import Booking, BookingItem
from clients.models import Client
from core.history import Change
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
    # Hashed like a password. Unlocks a device after the client signed on it (ADR 014).
    signing_pin = models.CharField(_("PIN for unlocking"), max_length=128, blank=True, default="")

    history_hidden_fields = ("signing_pin",)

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


class SkinReaction(models.TextChoices):
    NONE = "none", pgettext_lazy("skin reaction", "No reaction")
    SLIGHT_REDNESS = "slight_redness", pgettext_lazy("skin reaction", "Slight redness")
    STRONG_REDNESS = "strong_redness", pgettext_lazy("skin reaction", "Strong redness")
    SWELLING = "swelling", pgettext_lazy("skin reaction", "Swelling")
    OTHER = "other", pgettext_lazy("skin reaction", "Other")


class TreatmentRecord(TenantScopedModel):
    """What was done in one service of a visit. The client is the visit's, so a merge moves the
    record too; the visit cannot drop the service or change its client (``bookings.visits``)."""

    item = models.OneToOneField(
        BookingItem,
        on_delete=models.PROTECT,
        related_name="treatment_record",
        verbose_name=_("visit service"),
    )
    # Empty for a service without a record template.
    form_version = models.ForeignKey(
        FormVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("form version"),
    )
    # The filled-in fields with a copy of their labels and units (``records.clean_values``).
    values = models.JSONField(_("settings"), default=list, blank=True)
    products = models.CharField(_("products used"), max_length=500, blank=True, default="")
    reaction = models.CharField(
        _("skin reaction"), max_length=20, choices=SkinReaction.choices, blank=True, default=""
    )
    notes = models.TextField(
        pgettext_lazy("treatment", "notes"), max_length=2000, blank=True, default=""
    )
    next_time = models.CharField(_("for the next time"), max_length=500, blank=True, default="")
    # Raised with every change; a correction that started from an older one is refused (ADR 008).
    version = models.PositiveIntegerField(_("version"), default=1)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("item", "form_version", "version")
    history_custom_fields: ClassVar[tuple[str, ...]] = ("values",)

    class Meta:
        verbose_name = _("treatment record")
        verbose_name_plural = _("treatment records")
        ordering = ["pk"]

    def __str__(self) -> str:
        return gettext("treatment record #%(number)s") % {"number": self.pk}

    @classmethod
    def history_custom_changes(cls, old: Self | None, new: Self) -> list[Change]:
        """Each changed field by its own label."""
        before = {row["id"]: row for row in old.values} if old else {}
        after = {row["id"]: row for row in new.values}
        changes = []
        for key in dict.fromkeys([*after, *before]):
            was, now = _shown(before.get(key)), _shown(after.get(key))
            if was != now:
                label = (after.get(key) or before[key])["label"]
                changes.append(Change(f"values.{key}", label, was, now))
        return changes


def _shown(row: dict[str, Any] | None) -> str | None:
    return " ".join(filter(None, [row["value"], row["unit"]])) if row else None


class SigningMode(models.TextChoices):
    DEVICE = "device", pgettext_lazy("signing", "On this device")
    CODE = "code", pgettext_lazy("signing", "With a QR code")


class SigningStatus(models.TextChoices):
    WAITING = "waiting", pgettext_lazy("signing", "Waiting for the client")
    SIGNED = "signed", pgettext_lazy("signing", "Signed")
    CANCELLED = "cancelled", pgettext_lazy("signing", "Cancelled")
    # The client is under 18 and came without a parent.
    NO_GUARDIAN = "no_guardian", pgettext_lazy("signing", "No parent present")


class SigningSession(TenantScopedModel):
    """The forms of one visit handed to the client, for 30 minutes and one signature (ADR 014)."""

    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        related_name="signing_sessions",
        verbose_name=_("visit"),
    )
    common = models.ForeignKey(
        FormVersion, on_delete=models.PROTECT, related_name="+", verbose_name=_("common part")
    )
    # A version approved after the hand-over does not change what the client is reading.
    versions = models.ManyToManyField(FormVersion, related_name="+", verbose_name=_("forms"))
    mode = models.CharField(_("way"), max_length=10, choices=SigningMode.choices)
    status = models.CharField(
        _("status"), max_length=20, choices=SigningStatus.choices, default=SigningStatus.WAITING
    )
    # SHA-256 of the token in the QR code; the token itself is not stored.
    token_hash = models.CharField(_("code"), max_length=64, blank=True, default="")
    # The first browser that opens the code gets a cookie instead of a login; its SHA-256.
    cookie_hash = models.CharField(_("cookie"), max_length=64, blank=True, default="")
    opened_at = models.DateTimeField(_("opened at"), null=True, blank=True)
    expires_at = models.DateTimeField(_("open until"))
    handed_over_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name=_("handed over by")
    )
    # Wrong PINs since the device was locked (``signing.check_pin``).
    pin_tries = models.PositiveSmallIntegerField(_("PIN tries"), default=0)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("token_hash", "cookie_hash", "pin_tries")

    class Meta:
        verbose_name = _("signing session")
        verbose_name_plural = _("signing sessions")
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["booking"],
                condition=Q(status=SigningStatus.WAITING),
                name="treatments_signing_one_waiting",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.booking}, {self.get_status_display()}"

    @property
    def is_open(self) -> bool:
        return self.status == SigningStatus.WAITING and self.expires_at > timezone.now()


class GuardianRole(models.TextChoices):
    PARENT = "parent", pgettext_lazy("guardian", "Parent")
    LEGAL_GUARDIAN = "legal_guardian", pgettext_lazy("guardian", "Legal guardian")


class TreatmentDecision(models.TextChoices):
    DONE = "done", pgettext_lazy("treatment", "Can be done")
    NOT_DONE = "not_done", pgettext_lazy("treatment", "Not done")


def signature_path(form: SignedForm, filename: str) -> str:
    return f"tenants/{form.tenant_id}/signed-forms/{uuid.uuid4().hex}.png"


def pdf_path(form: SignedForm, filename: str) -> str:
    return f"tenants/{form.tenant_id}/signed-forms/{uuid.uuid4().hex}.pdf"


class SignedForm(TenantScopedModel):
    """A form as the client signed it. Database triggers (migrations 0005 and 0009) refuse to
    change it: only voiding, the decision, a merge of clients, sealing and the first PDF may be
    written."""

    signing = models.ForeignKey(
        SigningSession,
        on_delete=models.PROTECT,
        related_name="signed_forms",
        verbose_name=_("signing session"),
    )
    booking = models.ForeignKey(
        Booking, on_delete=models.PROTECT, related_name="signed_forms", verbose_name=_("visit")
    )
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="signed_forms", verbose_name=_("client")
    )
    version = models.ForeignKey(
        FormVersion,
        on_delete=models.PROTECT,
        related_name="signed_forms",
        verbose_name=_("form version"),
    )
    # The texts with the answers and ticks, as they were on the screen
    # (``signed_forms._frozen_copy``).
    content = models.JSONField(_("content"))
    # Questions whose answers need attention.
    flags = models.JSONField(_("answers to check"), default=list, blank=True)
    is_minor = models.BooleanField(_("client under 18"), default=False)
    guardian_name = models.CharField(_("parent or guardian"), max_length=200, blank=True)
    guardian_role = models.CharField(
        _("role of the guardian"), max_length=20, choices=GuardianRole.choices, blank=True
    )
    signature = models.FileField(_("signature"), upload_to=signature_path, max_length=255)
    guardian_signature = models.FileField(
        _("signature of the guardian"), upload_to=signature_path, max_length=255, blank=True
    )
    # SHA-256 of the content and the signatures.
    content_hash = models.CharField(_("checksum"), max_length=64)
    pdf = models.FileField(_("PDF"), upload_to=pdf_path, max_length=255, blank=True)
    # The day the form counts for, in the time zone of the business.
    signed_on = models.DateField(_("signed on"))
    signed_at = models.DateTimeField(_("signed at"))
    device = models.CharField(_("device"), max_length=300, blank=True)
    handed_over_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name=_("handed over by")
    )
    # "Nic się nie zmieniło": the form whose answers she started from.
    previous = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("previous form"),
    )

    voided_at = models.DateTimeField(_("voided at"), null=True, blank=True)
    voided_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("voided by"),
    )
    void_reason = models.CharField(_("reason for voiding"), max_length=500, blank=True, default="")
    decision = models.CharField(
        _("decision"), max_length=10, choices=TreatmentDecision.choices, blank=True, default=""
    )
    decision_note = models.CharField(_("note to the decision"), max_length=500, blank=True)
    decided_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("decided by"),
    )
    decided_at = models.DateTimeField(_("decided at"), null=True, blank=True)
    # The client asked to remove her data inside the retention time: only whoever answers for
    # removing data opens the form, and it is deleted after this day (``retention``).
    sealed_at = models.DateTimeField(_("sealed at"), null=True, blank=True)
    sealed_until = models.DateField(_("kept until"), null=True, blank=True)

    history_hidden_fields: ClassVar[tuple[str, ...]] = (
        "content",
        "flags",
        "signature",
        "guardian_signature",
        "pdf",
        "content_hash",
        "device",
        "voided_by",
        "decided_by",
        "decided_at",
    )

    class Meta:
        verbose_name = _("signed form")
        verbose_name_plural = _("signed forms")
        ordering = ["pk"]
        constraints = [
            # A form signed twice at once would otherwise be saved twice.
            models.UniqueConstraint(
                fields=["signing", "version"], name="treatments_signed_once_per_signing"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version.template}, {self.signed_on:%d.%m.%Y}"

    @property
    def needs_check(self) -> bool:
        return bool(self.flags) and not self.decision and self.sealed_at is None


class AccessKind(models.TextChoices):
    FORM = "form", pgettext_lazy("access", "Signed form")
    PDF = "pdf", pgettext_lazy("access", "PDF of a signed form")
    RECORD = "record", pgettext_lazy("access", "Treatment record")
    # The records page of a visit: its own ones and the client's earlier ones.
    VISIT_RECORDS = "visit_records", pgettext_lazy("access", "Treatment records in a visit")
    COPY = "copy", pgettext_lazy("access", "Copy of the client's data")


class SensitiveAccess(TenantScopedModel):
    """Who opened a client's health data and when (``access.log_access``). No health data itself."""

    user = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name=_("person")
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="sensitive_accesses",
        verbose_name=_("client"),
    )
    kind = models.CharField(_("what was opened"), max_length=20, choices=AccessKind.choices)
    # Empty after the form or record is deleted; the entry stays.
    form = models.ForeignKey(
        SignedForm,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("signed form"),
    )
    record = models.ForeignKey(
        TreatmentRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("treatment record"),
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("visit"),
    )

    class Meta:
        verbose_name = _("opening of health data")
        verbose_name_plural = _("openings of health data")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}, #{self.client_id}"


class HealthConsentWithdrawal(TenantScopedModel):
    """The client took back the consent to store information about her health. A form she signs
    later is a new consent."""

    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="health_consent_withdrawals",
        verbose_name=_("client"),
    )
    withdrawn_on = models.DateField(_("withdrawn on"))
    recorded_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name=_("recorded by")
    )

    class Meta:
        verbose_name = _("withdrawn consent to store health information")
        verbose_name_plural = _("withdrawn consents to store health information")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"#{self.client_id}, {self.withdrawn_on:%d.%m.%Y}"


class HealthDataErasure(TenantScopedModel):
    """The log of forms and records deleted after their time: only ids, to delete them again after
    a restored backup."""

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="+", verbose_name=_("client")
    )
    forms = models.JSONField(_("signed forms"), default=list)
    records = models.JSONField(_("treatment records"), default=list)
    erased_at = models.DateTimeField(_("deleted at"))
    erased_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("deleted by"),
    )

    class Meta:
        verbose_name = _("deletion of health data")
        verbose_name_plural = _("deletions of health data")
        ordering = ["-erased_at", "-pk"]

    def __str__(self) -> str:
        return f"#{self.client_id}, {self.erased_at:%d.%m.%Y}"
