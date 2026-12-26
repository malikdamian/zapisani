"""The client base (step 2): clients, their tags, consents and where they heard of the salon."""

from decimal import Decimal
from typing import Any

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from core.history import Change
from core.models import OrderedModel, TenantScopedModel, User
from staff.models import StaffMember, hex_color

from .text import search_text

TAG_COLOR = "#E9ECEF"
# The change reason saved with the client that another one was merged into.
MERGED_FROM = "merged_from"
percent = [MinValueValidator(Decimal(0)), MaxValueValidator(Decimal(100))]


class ClientSource(OrderedModel):
    """Where a client heard of the salon, e.g. "Polecenie" or "Instagram"."""

    name = models.CharField(_("name"), max_length=100)

    class Meta:
        verbose_name = _("client source")
        verbose_name_plural = _("client sources")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint("tenant", Lower("name"), name="clients_source_unique_name"),
        ]

    def __str__(self) -> str:
        return self.name


class ClientTag(TenantScopedModel):
    """A label such as "Stała klientka"; tags replace the client groups of Beautymanago."""

    name = models.CharField(_("name"), max_length=50)
    color = models.CharField(_("colour"), max_length=7, default=TAG_COLOR, validators=[hex_color])
    is_archived = models.BooleanField(pgettext_lazy("tag", "archived"), default=False)

    class Meta:
        verbose_name = _("tag")
        verbose_name_plural = _("tags")
        ordering = [Lower("name"), "pk"]
        constraints = [
            models.UniqueConstraint("tenant", Lower("name"), name="clients_tag_unique_name"),
        ]

    def __str__(self) -> str:
        return self.name


class Gender(models.TextChoices):
    FEMALE = "female", _("Female")
    MALE = "male", _("Male")


class Client(TenantScopedModel):
    """A client of the salon. Archived, never deleted; a merged duplicate points to the kept one.

    The phone is E.164 and not unique: family members share one (see ``text.normalise_phone``).
    """

    first_name = models.CharField(_("first name"), max_length=100)
    last_name = models.CharField(_("last name"), max_length=100, blank=True, default="")
    phone = models.CharField(_("phone"), max_length=16, blank=True, default="")
    email = models.EmailField(_("e-mail address"), blank=True, default="")
    extra_contact = models.CharField(_("extra contact"), max_length=200, blank=True, default="")
    gender = models.CharField(
        _("gender"), max_length=10, choices=Gender.choices, blank=True, default=""
    )
    birth_day = models.PositiveSmallIntegerField(
        _("day of birth"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    birth_month = models.PositiveSmallIntegerField(
        _("month of birth"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    birth_year = models.PositiveSmallIntegerField(
        _("year of birth"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1900), MaxValueValidator(2100)],
    )
    address = models.CharField(_("address"), max_length=200, blank=True, default="")
    postal_code = models.CharField(_("postal code"), max_length=10, blank=True, default="")
    city = models.CharField(_("city"), max_length=100, blank=True, default="")
    # May hold health information (special category data): shown only inside the salon.
    alert = models.TextField(_("important information"), blank=True, default="")
    notes = models.TextField(_("notes"), blank=True, default="")
    referral_source = models.ForeignKey(
        ClientSource,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="clients",
        verbose_name=_("heard of the salon from"),
    )
    referred_by = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="referrals",
        verbose_name=_("referred by"),
    )
    # The name from the import when it matches no client.
    referred_by_text = models.CharField(
        _("referred by (name)"), max_length=200, blank=True, default=""
    )
    service_discount_pct = models.DecimalField(
        _("discount on services (%)"),
        max_digits=5,
        decimal_places=2,
        default=Decimal(0),
        validators=percent,
    )
    product_discount_pct = models.DecimalField(
        _("discount on products (%)"),
        max_digits=5,
        decimal_places=2,
        default=Decimal(0),
        validators=percent,
    )
    tags = models.ManyToManyField(
        ClientTag, blank=True, related_name="clients", verbose_name=_("tags")
    )
    external_id = models.CharField(_("Beautymanago code"), max_length=50, blank=True, default="")
    legacy_last_visit_at = models.DateTimeField(
        _("last visit in Beautymanago"), null=True, blank=True
    )
    legacy_last_staff = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("last staff member in Beautymanago"),
    )
    legacy_last_staff_text = models.CharField(
        _("last staff member in Beautymanago (name)"), max_length=200, blank=True, default=""
    )
    is_archived = models.BooleanField(pgettext_lazy("client", "archived"), default=False)
    merged_into = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="merged_clients",
        verbose_name=_("merged into"),
    )
    # Set when her personal data was removed on her request (see ``removal.py``).
    data_removed_at = models.DateTimeField(_("data removed at"), null=True, blank=True)
    # Set while she may not book online. It counts for every client with her phone.
    online_blocked_at = models.DateTimeField(_("online booking blocked at"), null=True, blank=True)
    online_blocked_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("online booking blocked by"),
    )
    online_block_reason = models.CharField(
        _("why online booking is blocked"), max_length=200, blank=True, default=""
    )
    # Name, e-mail and phone digits without case and diacritics, for the search.
    search_text = models.TextField(editable=False, default="")

    # The entry about the reason already says who blocked her and when.
    history_hidden_fields = ("search_text", "online_blocked_at", "online_blocked_by")

    class Meta:
        verbose_name = _("client")
        verbose_name_plural = _("clients")
        ordering = ["last_name", "first_name", "pk"]
        indexes = [models.Index(fields=["tenant", "phone"])]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "external_id"],
                condition=~Q(external_id=""),
                name="clients_client_unique_external_id",
            ),
            models.CheckConstraint(
                condition=Q(service_discount_pct__gte=0, service_discount_pct__lte=100)
                & Q(product_discount_pct__gte=0, product_discount_pct__lte=100),
                name="clients_client_discount_percent",
            ),
            models.CheckConstraint(
                condition=Q(birth_day__isnull=True) | Q(birth_day__gte=1, birth_day__lte=31),
                name="clients_client_birth_day",
            ),
            models.CheckConstraint(
                condition=Q(birth_month__isnull=True) | Q(birth_month__gte=1, birth_month__lte=12),
                name="clients_client_birth_month",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.search_text = search_text(
            self.first_name, self.last_name, self.email, self.phone.removeprefix("+")
        )
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "search_text"}
        super().save(*args, **kwargs)

    @classmethod
    def history_reason_changes(cls, reason: str) -> list[Change]:
        """The merge in the history of the client that stayed (see ``merge.merge_clients``)."""
        kind, _separator, pk = reason.partition(":")
        if kind != MERGED_FROM or not pk.isdigit():
            return []
        other = cls.objects.filter(pk=int(pk)).first()
        return [Change(MERGED_FROM, gettext("Merged with"), None, str(other or f"#{pk}"))]

    @property
    def online_block(self) -> Client | None:
        return self if self.online_blocked_at else None

    @property
    def current_consents(self) -> list[ClientConsent]:
        """The newest answer for each channel and purpose; an unsaved "no" where none exists.

        Reads ``consents.all()``, so a list with prefetched consents needs no query per client.
        """
        newest: dict[tuple[str, str], ClientConsent] = {}
        for consent in self.consents.all():
            key = (consent.channel, consent.purpose)
            if key not in newest or consent.recorded_at > newest[key].recorded_at:
                newest[key] = consent
        return [
            newest.get((channel, purpose))
            or ClientConsent(
                client=self,
                channel=channel,
                purpose=purpose,
                granted=False,
                recorded_at=None,  # type: ignore[misc]
            )
            for channel in ConsentChannel
            for purpose in ConsentPurpose
        ]


class ConsentChannel(models.TextChoices):
    SMS = "sms", "SMS"
    EMAIL = "email", _("E-mail")


class ConsentPurpose(models.TextChoices):
    NOTIFICATIONS = "notifications", _("Notifications")
    MARKETING = "marketing", _("Marketing")


class ConsentSource(models.TextChoices):
    IMPORT = "import", _("Import from Beautymanago")
    RECEPTION = "reception", _("At the reception")
    FORM = "form", _("Form")
    ONLINE = "online", _("Online")


class ClientConsent(TenantScopedModel):
    """One answer of a client for one channel and purpose (RODO accountability).

    Rows are only added: a change is a new row, so the earlier answers stay. The newest row is
    the current state; without a row the answer is no.
    """

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="consents", verbose_name=_("client")
    )
    channel = models.CharField(_("channel"), max_length=10, choices=ConsentChannel.choices)
    purpose = models.CharField(_("purpose"), max_length=20, choices=ConsentPurpose.choices)
    granted = models.BooleanField(_("granted"))
    source = models.CharField(_("source"), max_length=20, choices=ConsentSource.choices)
    recorded_at = models.DateTimeField(_("recorded at"), default=timezone.now)
    recorded_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("recorded by"),
    )

    class Meta:
        verbose_name = _("consent")
        verbose_name_plural = _("consents")
        ordering = ["-recorded_at", "-pk"]
        indexes = [models.Index(fields=["client", "channel", "purpose", "-recorded_at"])]

    def __str__(self) -> str:
        return f"{self.client} {self.channel} {self.purpose}: {self.granted}"


class ClientRemoval(TenantScopedModel):
    """The log of removed personal data (RODO accountability): no name and no phone."""

    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="removals", verbose_name=_("client")
    )
    requested_on = models.DateField(_("requested on"))
    removed_at = models.DateTimeField(_("data removed at"), default=timezone.now)
    removed_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("removed by"),
    )
    # So a second import from Beautymanago does not bring her back (see ``removal.code_hashes``).
    external_id_hash = models.CharField(max_length=64, blank=True, default="", editable=False)

    class Meta:
        verbose_name = _("removal of client data")
        verbose_name_plural = _("removals of client data")
        ordering = ["-removed_at", "-pk"]

    def __str__(self) -> str:
        return f"#{self.client_id}"


class ClientNotDuplicate(TenantScopedModel):
    """Two clients someone marked as different people, e.g. a mother and daughter with one phone.

    The pair is stored with the lower id first, so it is stored once.
    """

    first = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="+", verbose_name=_("client")
    )
    second = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="+", verbose_name=_("other client")
    )

    class Meta:
        verbose_name = _("not a duplicate")
        verbose_name_plural = _("not duplicates")
        constraints = [
            models.UniqueConstraint(fields=["first", "second"], name="clients_not_duplicate_once"),
            models.CheckConstraint(
                condition=Q(first__lt=F("second")), name="clients_not_duplicate_ordered"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.first} / {self.second}"
