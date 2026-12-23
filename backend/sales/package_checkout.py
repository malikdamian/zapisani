"""Selling and using karnety in a checkout (PKG-2, ADR 012).

The karnety are locked first. What the checkout sells and uses is then counted in memory and saved
together with the sale."""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from clients.models import Client
from core.models import User
from finance.recurring import add_months
from services.models import Service

from .models import (
    Package,
    PackageUse,
    PackageUseKind,
    Sale,
    SaleItem,
    SaleItemKind,
    SaleMethod,
    SalePayment,
)
from .packages import CENT, ZERO, Balance, check_not_above_total, package_state, unusable

if TYPE_CHECKING:
    from .checkout import ItemInput, PaymentInput


@dataclass
class _Sold:
    """A new karnet, or an instalment for one the client has."""

    item: SaleItem
    package: Package
    services: list[Service]
    is_new: bool


@dataclass
class _Use:
    package: Package
    value: Decimal


def _money(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",") + " zł"


def _lock(ids: set[int]) -> list[Package]:
    # In one order, so two checkouts never wait for each other.
    return list(Package.objects.select_for_update().filter(pk__in=ids).order_by("pk"))


class PackageDesk:
    """The karnety of one checkout; make it inside the transaction that saves the sale.

    Uses and items are found by the index of their item in the checkout. ``day`` is when the money
    is taken, ``performed_on`` the day of the visit, on which a karnet must be valid.
    """

    def __init__(
        self,
        client: Client | None,
        day: dt.date,
        performed_on: dt.date,
        items: Sequence[ItemInput],
        payments: Sequence[PaymentInput],
    ) -> None:
        self.client = client
        self.day = day
        self.performed_on = performed_on
        self.item_errors: list[str] = []
        self.payment_errors: list[str] = []
        self.sold: dict[int, _Sold] = {}
        self.uses: dict[int, _Use] = {}
        chosen = [entry.package for entry in items] + [payment.package for payment in payments]
        # Counted after locking: a checkout that waited must see what the other one took.
        self._balances = {
            package.pk: Balance.of(package, day)
            for package in _lock({package.pk for package in chosen if package is not None})
        }
        self._new: dict[int, Balance] = {}
        for index, entry in enumerate(items):
            if entry.kind == SaleItemKind.PACKAGE:
                self._sell(index, entry)
        for payment in payments:
            if payment.method == SaleMethod.PACKAGE:
                problem = self._use(payment, items)
                if problem:
                    self.payment_errors.append(problem)

    @property
    def covered_total(self) -> Decimal:
        return sum((use.value for use in self.uses.values()), ZERO)

    def _sell(self, index: int, entry: ItemInput) -> None:
        if self.client is None:
            problem: str | None = _("Choose the client: a karnet belongs to one person.")
        elif entry.discount or entry.is_free:
            problem = _("A karnet has its own price; a discount cannot be added.")
        elif entry.package is not None:
            problem = self._instalment(index, entry, self._balances[entry.package.pk].package)
        else:
            problem = self._new_package(index, entry, self.client)
        if problem:
            self.item_errors.append(problem)

    def _new_package(self, index: int, entry: ItemInput, client: Client) -> str | None:
        offer = entry.package_offer
        if offer is None:
            return _("Choose the kind of karnet.")
        if offer.is_archived:
            return _("%(name)s is archived.") % {"name": offer.name}
        services = list(offer.services.all())
        treatments = offer.treatments if entry.treatments is None else entry.treatments
        price = offer.price if entry.package_price is None else entry.package_price
        if price < treatments * CENT:
            return _("Enter the price of %(name)s.") % {"name": offer.name}
        paid = price if entry.list_price is None else entry.list_price
        if not ZERO < paid <= price:
            return _("The first instalment must be more than 0 and at most %(price)s.") % {
                "price": _money(price)
            }
        valid_until = entry.valid_until or add_months(self.day, offer.validity_months)
        if valid_until < self.day:
            return _("A new karnet must be valid at least until today.")
        package = Package(
            tenant=client.tenant,
            client=client,
            offer=offer,
            name=offer.name,
            treatments=treatments,
            price=price,
            vat_rate=services[0].vat_rate,
            valid_until=valid_until,
        )
        self.sold[index] = _Sold(self._item(package, paid), package, services, is_new=True)
        self._new[index] = Balance(package, treatments, price)
        return None

    def _instalment(self, index: int, entry: ItemInput, package: Package) -> str | None:
        if self.client is None or package.client_id != self.client.pk:
            return _("Karnet %(name)s belongs to another client.") % {"name": package.name}
        if package.ended_at is not None:
            return _("Karnet %(name)s is ended.") % {"name": package.name}
        if any(sold.package is package for sold in self.sold.values()):
            return _("Karnet %(name)s is in the checkout twice.") % {"name": package.name}
        owed = package_state(package, self.day).owed
        paid = owed if entry.list_price is None else entry.list_price
        if owed <= 0:
            return _("Karnet %(name)s is already paid.") % {"name": package.name}
        if not ZERO < paid <= owed:
            return _("Only %(owed)s is left to pay for karnet %(name)s.") % {
                "owed": _money(owed),
                "name": package.name,
            }
        self.sold[index] = _Sold(self._item(package, paid), package, [], is_new=False)
        return None

    @staticmethod
    def _item(package: Package, paid: Decimal) -> SaleItem:
        name = _("Karnet: %(name)s") if paid == package.price else _("Karnet: %(name)s, instalment")
        return SaleItem(
            kind=SaleItemKind.PACKAGE,
            name=(name % {"name": package.name})[:200],
            list_price=paid,
            vat_rate=package.vat_rate,
        )

    def _use(self, payment: PaymentInput, items: Sequence[ItemInput]) -> str | None:
        index = payment.item
        if index is None or not 0 <= index < len(items):
            return _("Choose the service the karnet pays for.")
        entry = items[index]
        service = entry.booking_item.service if entry.booking_item else entry.service
        if entry.kind != SaleItemKind.SERVICE or service is None:
            return _("A karnet can pay only for a service.")
        if index in self.uses:
            return _("%(name)s is already covered by a karnet.") % {"name": service.name}
        if entry.discount or entry.is_free:
            return _("%(name)s is paid with a karnet, so it cannot be free or have a discount.") % {
                "name": service.name
            }
        if payment.package is not None:
            balance = self._balances[payment.package.pk]
            includes = balance.package.services.filter(pk=service.pk).exists()
        elif payment.package_item in self._new:
            balance = self._new[payment.package_item]
            includes = service in self.sold[payment.package_item].services
        else:
            return _("Choose the karnet.")
        package = balance.package
        if self.client is None or package.client_id != self.client.pk:
            return _("Karnet %(name)s belongs to another client.") % {"name": package.name}
        if not includes:
            return _("Karnet %(name)s does not include %(service)s.") % {
                "name": package.name,
                "service": service.name,
            }
        problem = unusable(balance, self.performed_on)
        if problem:
            return problem
        value = balance.take()
        if payment.amount and payment.amount != value:
            return _("A treatment of karnet %(name)s is now worth %(value)s.") % {
                "name": package.name,
                "value": _money(value),
            }
        self.uses[index] = _Use(package, value)
        return None

    def save_sold(self, sale: Sale, user: User) -> None:
        for sold in self.sold.values():
            if sold.is_new:
                sold.package.sale, sold.package.created_by = sale, user
                sold.package.save()
                sold.package.services.set(sold.services)
            sold.item.package = sold.package

    def save_uses(self, sale: Sale, items: Sequence[SaleItem], user: User) -> int:
        """After the items were saved; returns how many payments it made."""
        for position, (index, use) in enumerate(sorted(self.uses.items())):
            item = items[index]
            taken = PackageUse.objects.create(
                tenant=sale.tenant,
                package=use.package,
                kind=PackageUseKind.TREATMENT,
                value=use.value,
                date=self.performed_on,
                booking_item=item.booking_item,
                staff_member=item.staff_member,
                created_by=user,
            )
            SalePayment.objects.create(
                tenant=sale.tenant,
                sale=sale,
                position=position,
                method=SaleMethod.PACKAGE,
                amount=use.value,
                sale_item=item,
                package_use=taken,
            )
        return len(self.uses)


def void_packages(sale: Sale, user: User, reason: str) -> None:
    """Gives back the treatments of a sale being voided and ends the karnety it sold."""
    uses = PackageUse.objects.filter(payment__sale=sale)
    ids = {use.package_id for use in uses}
    ids |= {item.package_id for item in sale.items.all() if item.package_id is not None}
    packages = _lock(ids)
    for package in packages:
        if package.ended_at is not None:
            raise ValidationError(
                {
                    "sale": [
                        _("Karnet %(name)s is ended, so its sales cannot be voided.")
                        % {"name": package.name}
                    ]
                }
            )
    for use in uses:
        use.is_cancelled = True
        use.save()
    for package in packages:
        check_not_above_total(package)
        if package.sale_id != sale.pk:
            continue
        used = package.uses.filter(
            is_cancelled=False, kind__in=[PackageUseKind.TREATMENT, PackageUseKind.NO_SHOW]
        )
        paid = package.sale_items.filter(sale__is_voided=False).exclude(sale=sale)
        if used.exists() or paid.exists():
            raise ValidationError(
                {
                    "sale": [
                        _("Karnet %(name)s sold in this sale was already used or paid for later.")
                        % {"name": package.name}
                    ]
                }
            )
        package.ended_at, package.ended_by = timezone.now(), user
        package.end_reason = reason
        package.save()
