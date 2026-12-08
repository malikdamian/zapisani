from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import Membership, TenantScopedModel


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

    class Meta:
        verbose_name = _("staff member")
        verbose_name_plural = _("staff members")
        ordering = ["first_name", "last_name", "pk"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()
