"""What ``manage_finance`` does to a karnet outside a checkout (PKG-6, DECISIONS.md "Karnety"):
a new end date, a corrected number of treatments, ending it with a refund, and karnety sold
before the switch-over."""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from clients.models import Client
from core.models import Membership
from finance.defaults import refunds_category
from finance.models import Expense, PaymentMethod
from finance.recurring import tenant_today
from services.models import Service

from .checkout import check_day_open
from .models import Package, PackageOffer, PackageUse, PackageUseKind
from .packages import CENT, ZERO, package_state, treatments_value, vat_rates


def _lock(package: Package) -> Package:
    """The karnet locked for the change; an ended one stays as it was settled."""
    locked = Package.objects.select_for_update().get(pk=package.pk)
    if locked.ended_at is not None:
        raise ValidationError({"package": [_("Karnet %(name)s is ended.") % {"name": locked.name}]})
    return locked


def extend_package(package: Package, valid_until: dt.date) -> None:
    with transaction.atomic():
        package = _lock(package)
        if valid_until < tenant_today(package.tenant):
            raise ValidationError({"valid_until": [_("Choose today or a later day.")]})
        package.valid_until = valid_until
        package.save()


def correct_package(membership: Membership, package: Package, left: int, note: str) -> None:
    """Sets how many treatments are left. Taken off or given back, they keep their value, so the
    values of all treatments still add up to the price."""
    with transaction.atomic():
        package = _lock(package)
        day = tenant_today(package.tenant)
        state = package_state(package, day)
        if not 0 <= left <= package.treatments:
            raise ValidationError(
                {"left": [_("Enter a number from 0 to %(total)s.") % {"total": package.treatments}]}
            )
        count = state.left - left
        if count == 0:
            raise ValidationError({"left": [_("The karnet already has this many treatments.")]})
        if count > 0:
            value = treatments_value(package.price - state.used_value, state.left, count)
        else:
            value = -treatments_value(state.used_value, state.used, -count)
        PackageUse.objects.create(
            tenant=package.tenant,
            package=package,
            kind=PackageUseKind.CORRECTION,
            count=count,
            value=value,
            date=day,
            note=note,
            created_by=membership.user,
        )


def end_package(
    membership: Membership, package: Package, reason: str, refund: Decimal, method: str
) -> None:
    """Ends the karnet. Money given back is an expense of today, in cash from the cash box."""
    with transaction.atomic():
        package = _lock(package)
        day = tenant_today(package.tenant)
        paid = package_state(package, day).paid
        if refund > paid:
            raise ValidationError(
                {
                    "refund": [
                        _("The client paid %(paid)s for this karnet.")
                        % {"paid": f"{paid:.2f}".replace(".", ",") + " zł"}
                    ]
                }
            )
        if refund > ZERO:
            check_day_open(package.tenant, day)
            package.refund = Expense.objects.create(
                tenant=package.tenant,
                date=day,
                gross_amount=refund,
                category=refunds_category(package.tenant),
                payment_method=method,
                from_cash_box=method == PaymentMethod.CASH,
                description=_("Refund for karnet %(name)s: %(reason)s")
                % {"name": package.name, "reason": reason},
                created_by=membership.user,
            )
        package.ended_at, package.ended_by = timezone.now(), membership.user
        package.end_reason = reason
        package.save()


@dataclass(frozen=True)
class EarlierPackage:
    client: Client
    treatments: int
    price: Decimal
    used: int
    owed: Decimal
    valid_until: dt.date
    # The kind, or a name and services when it was of a kind the salon no longer sells.
    offer: PackageOffer | None = None
    name: str = ""
    services: Sequence[Service] = ()
    note: str = ""


def add_earlier_package(membership: Membership, data: EarlierPackage) -> Package:
    """A karnet sold before the switch-over. Its money was counted then, so it makes no sale and
    no revenue; only what is still owed will be paid here."""
    day = tenant_today(membership.tenant)
    services = list(data.offer.services.all()) if data.offer else list(data.services)
    name = data.name or (data.offer.name if data.offer else "")
    errors: dict[str, list[str]] = {}
    if not name:
        errors["name"] = [_("Enter the name.")]
    if not services:
        errors["services"] = [_("Choose at least one service.")]
    elif len(vat_rates(services)) > 1:
        errors["services"] = [_("All services of a karnet need the same VAT rate.")]
    if data.used >= data.treatments:
        errors["used"] = [_("At least one treatment must be left.")]
    if data.price < data.treatments * CENT:
        errors["price"] = [_("Enter the price.")]
    elif data.owed > data.price:
        errors["owed"] = [_("The client cannot owe more than the price.")]
    if data.valid_until < day:
        errors["valid_until"] = [_("Choose today or a later day.")]
    if errors:
        raise ValidationError(errors)
    with transaction.atomic():
        package = Package.objects.create(
            tenant=membership.tenant,
            client=data.client,
            offer=data.offer,
            name=name,
            treatments=data.treatments,
            price=data.price,
            paid_before=data.price - data.owed,
            vat_rate=services[0].vat_rate,
            valid_until=data.valid_until,
            note=data.note,
            created_by=membership.user,
        )
        package.services.set(services)
        if data.used:
            PackageUse.objects.create(
                tenant=package.tenant,
                package=package,
                kind=PackageUseKind.EARLIER,
                count=data.used,
                value=treatments_value(package.price, package.treatments, data.used),
                date=day,
                created_by=membership.user,
            )
    return package
