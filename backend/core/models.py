import zoneinfo
from collections.abc import Iterable
from typing import Any, ClassVar, Self

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from simple_history.models import HistoricalRecords

from .history import Change


def validate_time_zone(value: str) -> None:
    if value not in zoneinfo.available_timezones():
        raise ValidationError(_("%(value)s is not a valid time zone."), params={"value": value})


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        abstract = True


class Tenant(TimeStampedModel):
    """A business (salon) using the app. Every business record belongs to exactly one tenant."""

    name = models.CharField(_("name"), max_length=200)
    # Max 63 characters, so the slug can become a subdomain in the SaaS phase.
    slug = models.SlugField(_("slug"), max_length=63, unique=True)
    time_zone = models.CharField(
        _("time zone"), max_length=64, default="Europe/Warsaw", validators=[validate_time_zone]
    )
    currency = models.CharField(_("currency"), max_length=3, default="PLN")
    settings = models.JSONField(_("settings"), default=dict, blank=True)
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        verbose_name = _("tenant")
        verbose_name_plural = _("tenants")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class TenantQuerySet[M: TenantScopedModel](models.QuerySet[M]):
    def for_tenant(self, tenant: Tenant) -> Self:
        if tenant is None:
            raise ValueError("A tenant is required.")
        return self.filter(tenant=tenant)


class TenantScopedModel(TimeStampedModel):
    """Base class for every business model (ADR 002).

    The default manager is not filtered (Django needs that for admin and relations).
    API code must filter by tenant: views through TenantScopedViewSetMixin,
    other code through ``Model.objects.for_tenant(tenant)``.
    """

    tenant = models.ForeignKey(
        Tenant, on_delete=models.PROTECT, related_name="+", verbose_name=_("tenant")
    )

    objects = TenantQuerySet.as_manager()
    # Every subclass gets its own history table; core.history reads it.
    history = HistoricalRecords(inherit=True)

    # Fields that history_custom_changes() describes instead of the generic field diff.
    history_custom_fields: ClassVar[tuple[str, ...]] = ()
    # Technical fields of the model that people do not need to see in the history.
    history_hidden_fields: ClassVar[tuple[str, ...]] = ()

    class Meta:
        abstract = True

    @classmethod
    def history_custom_changes(cls, old: Self | None, new: Self) -> list[Change]:
        return []

    @classmethod
    def history_reason_changes(cls, reason: str) -> list[Change]:
        """Lines for a reason stored with a save (``record._change_reason``), e.g. a merge."""
        return []


class OrderedModel(TenantScopedModel):
    """Items people put in order by hand and archive instead of deleting (see ``ordering.py``)."""

    position = models.PositiveIntegerField(_("position"), default=0)
    is_archived = models.BooleanField(_("archived"), default=False)

    history_hidden_fields: ClassVar[tuple[str, ...]] = ("position",)

    class Meta:
        abstract = True


class UserManager(BaseUserManager["User"]):
    """Manager for a user model that logs in with e-mail instead of a username."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields: Any) -> User:
        if not email:
            raise ValueError("The e-mail address is required.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields: Any) -> User:
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> User:
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["is_staff"] is not True or extra_fields["is_superuser"] is not True:
            raise ValueError("A superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, username: str | None) -> User:
        return self.get(email__iexact=username)

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        return (email or "").strip().lower()


class User(AbstractUser):
    """A person who can log in. Login is the e-mail address (case-insensitive)."""

    username = None  # type: ignore[assignment]  # The e-mail is the login.
    email = models.EmailField(_("e-mail address"), unique=True)

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    objects: ClassVar[UserManager] = UserManager()

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        constraints = [
            models.UniqueConstraint(Lower("email"), name="core_user_email_ci_unique"),
        ]

    def __str__(self) -> str:
        return self.email

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.email = UserManager.normalize_email(self.email)
        super().save(*args, **kwargs)


class Role(models.TextChoices):
    OWNER = "owner", _("Owner")
    MANAGER = "manager", _("Manager")
    RECEPTION = "reception", _("Reception")
    STAFF = "staff", _("Staff")


class Perm(models.TextChoices):
    VIEW_FINANCE = "view_finance", _("View finance")
    MANAGE_FINANCE = "manage_finance", _("Manage finance")
    VIEW_ALL_EARNINGS = "view_all_earnings", _("View everyone's earnings")
    VIEW_OWN_EARNINGS = "view_own_earnings", _("View own earnings")
    EDIT_OWN_SCHEDULE = "edit_own_schedule", _("Edit own schedule")
    VIEW_ALL_SCHEDULES = "view_all_schedules", _("View everyone's schedules")
    EDIT_ALL_SCHEDULES = "edit_all_schedules", _("Edit everyone's schedules")
    MANAGE_STAFF = "manage_staff", _("Manage staff and their permissions")
    MANAGE_SERVICES = "manage_services", _("Manage services")
    MANAGE_SETTINGS = "manage_settings", _("Manage settings")
    EXPORT_DATA = "export_data", _("Export data")
    CASH_DESK = "cash_desk", _("Use the cash desk")
    CLOSE_VISITS = "close_visits", _("Check out visits and use vouchers")
    VIEW_ALL_BOOKINGS = "view_all_bookings", _("See everyone's visits and all clients")
    MANAGE_CLIENTS = "manage_clients", _("Manage clients")
    MANAGE_OWN_BOOKINGS = "manage_own_bookings", _("Book and change own visits")
    MANAGE_ALL_BOOKINGS = "manage_all_bookings", _("Book and change everyone's visits")
    OVERRIDE_BOOKING_RULES = "override_booking_rules", _("Save visits despite warnings")
    CORRECT_BOOKINGS = "correct_bookings", _("Correct finished visits")
    DELETE_BOOKINGS = "delete_bookings", _("Delete visits made by mistake")
    MANAGE_MESSAGING = "manage_messaging", _("Manage SMS and e-mail messages")
    REMOVE_CLIENT_DATA = "remove_client_data", _("Remove a client's personal data")
    TREATMENT_RECORDS = "treatment_records", _("See and write consent forms and treatment records")


# Defaults per role. A person's flags can differ through Membership.permission_overrides.
ROLE_PERMISSIONS: dict[str, frozenset[Perm]] = {
    Role.OWNER: frozenset(Perm),
    # Deleting a visit made by mistake is for the owner (DECISIONS.md "Appointment statuses"), and
    # so is removing a client's data, which cannot be undone.
    Role.MANAGER: frozenset(Perm) - {Perm.DELETE_BOOKINGS, Perm.REMOVE_CLIENT_DATA},
    # Reception books visits for everyone, so it sees who works when.
    Role.RECEPTION: frozenset(
        {
            Perm.EDIT_OWN_SCHEDULE,
            Perm.VIEW_OWN_EARNINGS,
            Perm.VIEW_ALL_SCHEDULES,
            Perm.CASH_DESK,
            Perm.CLOSE_VISITS,
            Perm.VIEW_ALL_BOOKINGS,
            Perm.MANAGE_CLIENTS,
            Perm.MANAGE_OWN_BOOKINGS,
            Perm.MANAGE_ALL_BOOKINGS,
        }
    ),
    # Staff see only their calendar (UXR-8); the owner switches on more for one person.
    Role.STAFF: frozenset(),
}


class Membership(TenantScopedModel):
    """Links a user to a business with a role. Deactivated, never deleted.

    One person can work for several businesses in the SaaS phase; for now the app uses the
    user's oldest active membership (see ``core.tenancy.get_active_membership``).
    """

    user = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="memberships", verbose_name=_("user")
    )
    role = models.CharField(_("role"), max_length=20, choices=Role.choices, default=Role.STAFF)
    is_active = models.BooleanField(_("active"), default=True)
    # Only the flags that differ from the role defaults, so new flags follow the defaults.
    permission_overrides = models.JSONField(_("permission overrides"), default=dict, blank=True)

    history_custom_fields = ("permission_overrides",)

    class Meta:
        verbose_name = _("membership")
        verbose_name_plural = _("memberships")
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user"], name="core_membership_one_per_tenant"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.tenant} ({self.role})"

    @property
    def permissions(self) -> list[Perm]:
        """Effective flags, in the order of ``Perm``. The owner always has all of them."""
        if self.role == Role.OWNER:
            return list(Perm)
        defaults = ROLE_PERMISSIONS[self.role]
        return [
            perm for perm in Perm if self.permission_overrides.get(perm.value, perm in defaults)
        ]

    @classmethod
    def history_custom_changes(cls, old: Membership | None, new: Membership) -> list[Change]:
        """Permission changes as the flags given and taken away, not the stored overrides."""
        before = set(old.permissions) if old else set()
        after = set(new.permissions)
        changes = []
        for name, label, flags in [
            ("permissions_given", gettext("Permissions given"), after - before),
            ("permissions_taken_away", gettext("Permissions taken away"), before - after),
        ]:
            if flags:
                text = ", ".join(str(perm.label) for perm in Perm if perm in flags)
                changes.append(Change(name, label, None, text))
        return changes

    def has_perm(self, perm: Perm | str) -> bool:
        return perm in self.permissions

    def set_permissions(self, permissions: Iterable[str]) -> None:
        wanted = {Perm(perm) for perm in permissions}
        defaults = ROLE_PERMISSIONS[self.role]
        self.permission_overrides = {
            perm.value: perm in wanted for perm in Perm if (perm in wanted) != (perm in defaults)
        }
