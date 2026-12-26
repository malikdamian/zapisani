from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import Membership, TenantScopedModel
from services.models import Resource, ResourceType, Service, ServiceCategory

# Light colours, so names stay readable in dark text on calendar tiles. The frontend shows the
# same list (src/pages/staff/people/colors.ts).
PALETTE = (
    "#FFC9C9",
    "#FCC2D7",
    "#EEBEFA",
    "#D0BFFF",
    "#BAC8FF",
    "#A5D8FF",
    "#99E9F2",
    "#96F2D7",
    "#B2F2BB",
    "#D8F5A2",
    "#FFEC99",
    "#FFD8A8",
)

hex_color = RegexValidator(r"^#[0-9A-Fa-f]{6}$", _("Enter the colour as #RRGGBB."))


class StaffMember(TenantScopedModel):
    """A person who works in the salon. Deactivated, never deleted.

    Not the same as a ``Membership``: a person may work without an account in the app, and an
    account (e.g. an accountant's) may belong to nobody on the staff.
    """

    first_name = models.CharField(_("first name"), max_length=100)
    last_name = models.CharField(_("last name"), max_length=100, blank=True, default="")
    is_active = models.BooleanField(pgettext_lazy("staff member", "active"), default=True)
    membership = models.OneToOneField(
        Membership,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff_member",
        verbose_name=_("account in the app"),
    )
    color = models.CharField(_("colour"), max_length=7, default=PALETTE[0], validators=[hex_color])
    takes_bookings = models.BooleanField(_("takes bookings"), default=True)
    # Also needs ``takes_bookings``.
    bookable_online = models.BooleanField(_("bookable online"), default=False)
    # The order of the people in the calendar.
    position = models.PositiveIntegerField(_("position"), default=0)

    history_hidden_fields = ("position",)

    class Meta:
        verbose_name = _("staff member")
        verbose_name_plural = _("staff members")
        ordering = ["position", "first_name", "last_name", "pk"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def services(self) -> list[Service]:
        return sorted((link.service for link in self.service_links.all()), key=lambda s: s.pk)

    @property
    def stations(self) -> list[Resource]:
        return sorted((link.resource for link in self.station_links.all()), key=lambda r: r.pk)


class StaffService(TenantScopedModel):
    """A service the person performs, so the calendar offers her for it."""

    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.CASCADE,
        related_name="service_links",
        verbose_name=_("staff member"),
    )
    service = models.ForeignKey(
        Service, on_delete=models.CASCADE, related_name="staff_links", verbose_name=_("service")
    )

    class Meta:
        verbose_name = _("service of a person")
        verbose_name_plural = _("services of people")
        constraints = [
            models.UniqueConstraint(
                fields=["staff_member", "service"], name="unique_staff_member_service"
            )
        ]

    def __str__(self) -> str:
        return f"{self.staff_member}: {self.service}"


class StaffStation(TenantScopedModel):
    """A station of the person's own: her table. The calendar picks a free one of hers first."""

    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.CASCADE,
        related_name="station_links",
        verbose_name=_("staff member"),
    )
    # The type of ``resource``, copied to find her stations of a type without a join.
    resource_type = models.ForeignKey(
        ResourceType, on_delete=models.CASCADE, related_name="+", verbose_name=_("station type")
    )
    resource = models.ForeignKey(
        Resource, on_delete=models.CASCADE, related_name="staff_links", verbose_name=_("station")
    )

    class Meta:
        verbose_name = _("own station")
        verbose_name_plural = _("own stations")
        constraints = [
            models.UniqueConstraint(
                fields=["staff_member", "resource"], name="unique_staff_member_station"
            )
        ]

    def __str__(self) -> str:
        return f"{self.staff_member}: {self.resource}"


class CommissionRate(TenantScopedModel):
    """A person's commission from a date: her default, or for one category or one service.

    A change adds a row from its date, so past visits keep their rate (``commission.py``).
    """

    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        related_name="commission_rates",
        verbose_name=_("person"),
    )
    category = models.ForeignKey(
        ServiceCategory,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("category"),
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("service"),
    )
    # Empty: from this date a category or a service follows the broader rate again (the API
    # always sets the default; an empty one would mean 0%).
    rate = models.DecimalField(
        _("rate (%)"),
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    valid_from = models.DateField(_("valid from"))

    class Meta:
        verbose_name = _("commission rate")
        verbose_name_plural = _("commission rates")
        ordering = ["staff_member", "category", "service", "valid_from", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(category__isnull=True) | Q(service__isnull=True),
                name="commission_rate_category_or_service",
            ),
            models.CheckConstraint(
                condition=Q(rate__isnull=True) | Q(rate__gte=0, rate__lte=100),
                name="commission_rate_percent",
            ),
            models.UniqueConstraint(
                fields=["staff_member", "category", "service", "valid_from"],
                nulls_distinct=False,
                name="commission_rate_one_per_day",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff_member} {self.rate}% from {self.valid_from}"
