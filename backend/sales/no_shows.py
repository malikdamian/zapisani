"""Treatments a no-show takes from karnety (PKG-5, DECISIONS.md "Karnety"). Only when someone
chooses it for a visit: it earns no commission and no revenue, and undoing the no-show gives it
back."""

import datetime as dt
from collections.abc import Collection

from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import Booking
from core.models import User

from .models import Package, PackageUse, PackageUseKind
from .packages import check_not_above_total, plan_uses


def lock_packages(booking: Booking) -> None:
    """Locks the client's karnety. Call it before the visit is locked and take them in this order:
    a checkout does the same, so the two never wait for each other."""
    list(Package.objects.select_for_update().filter(client=booking.client_id).order_by("pk"))


def take_no_show(booking: Booking, items: Collection[int], day: dt.date, user: User) -> None:
    """Takes a treatment for each of the visit's services in ``items``, from the karnet that a
    checkout would choose."""
    services = {item.pk: item for item in booking.items.select_related("service")}
    if not set(items) <= services.keys():
        raise ValidationError({"package_items": [_("Choose services of this visit.")]})
    planned = plan_uses([(booking, day)], only=set(items))
    missing = sorted(services[pk].service.name for pk in set(items) - planned.keys())
    if missing:
        raise ValidationError(
            {
                "package_items": [
                    _("The client has no karnet for %(names)s now.") % {"names": ", ".join(missing)}
                ]
            }
        )
    for item, use in planned.items():
        PackageUse.objects.create(
            tenant=booking.tenant,
            package=use.package,
            kind=PackageUseKind.NO_SHOW,
            value=use.value,
            date=day,
            booking_item=services[item],
            created_by=user,
        )


def give_back_no_show(booking: Booking) -> None:
    uses = PackageUse.objects.filter(
        booking_item__booking=booking, kind=PackageUseKind.NO_SHOW, is_cancelled=False
    ).select_related("package")
    for use in uses:
        if use.package.ended_at is not None:
            raise ValidationError(
                {
                    "status": [
                        _("Karnet %(name)s is ended, so this no-show cannot be undone.")
                        % {"name": use.package.name}
                    ]
                }
            )
        use.is_cancelled = True
        use.save()
        check_not_above_total(use.package)
