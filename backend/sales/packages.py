"""Karnety (PKG-1, DECISIONS.md "Karnety"): what is left of them, what they are worth and which
one fits a visit. Everything is counted from the uses and the sale items."""

import datetime as dt
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db.models import (
    Count,
    DecimalField,
    F,
    IntegerField,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
)
from django.db.models.functions import Coalesce
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import Booking, BookingItem, BookingStatus
from clients.models import Client
from clients.text import fold
from core.models import Tenant
from services.models import Service

from .models import Package, PackageOffer, PackageStatus, PackageUse, SaleItem

CENT = Decimal("0.01")
ZERO = Decimal(0)
ENDING_DAYS = 30
MONEY = DecimalField(max_digits=12, decimal_places=2)

# Karnety from ``with_counts``; the type checker does not see the added fields.
type CountedPackages = QuerySet[Any]


@dataclass(frozen=True)
class PackageState:
    used: int
    left: int
    # The value of the treatments used, and of the next one; None when none is left.
    used_value: Decimal
    next_value: Decimal | None
    paid: Decimal
    owed: Decimal
    status: PackageStatus


def with_counts(packages: QuerySet[Package]) -> CountedPackages:
    """Adds ``used_count``, ``used_value`` and ``paid_total``, so a list needs no query per row."""
    uses = PackageUse.objects.filter(package=OuterRef("pk"), is_cancelled=False).order_by()
    paid = SaleItem.objects.filter(package=OuterRef("pk"), sale__is_voided=False).order_by()

    def total(rows: QuerySet[PackageUse] | QuerySet[SaleItem], field: str) -> Subquery:
        return Subquery(rows.values("package").annotate(total=Sum(field)).values("total"))

    return packages.annotate(
        used_count=Coalesce(total(uses, "count"), 0, output_field=IntegerField()),
        used_value=Coalesce(total(uses, "value"), ZERO, output_field=MONEY),
        paid_total=F("paid_before") + Coalesce(total(paid, "price"), ZERO, output_field=MONEY),
    )


def treatments_value(value_left: Decimal, left: int, count: int = 1) -> Decimal:
    """What the next ``count`` treatments are worth. The last one takes the rounding remainder,
    so all values add up to the price."""
    if count >= left:
        return value_left
    return (value_left * count / left).quantize(CENT, rounding=ROUND_HALF_UP)


def package_state(package: Package, day: dt.date) -> PackageState:
    """The state on ``day``; counted now unless the karnet comes from ``with_counts``."""
    if not hasattr(package, "used_count"):
        package = with_counts(Package.objects.filter(pk=package.pk)).get()
    used: int = getattr(package, "used_count", 0)
    used_value: Decimal = getattr(package, "used_value", ZERO)
    paid: Decimal = getattr(package, "paid_total", ZERO)
    left = package.treatments - used
    if package.ended_at is not None:
        status = PackageStatus.ENDED
    elif left <= 0:
        status = PackageStatus.USED
    elif package.valid_until < day:
        status = PackageStatus.EXPIRED
    else:
        status = PackageStatus.ACTIVE
    return PackageState(
        used=used,
        left=left,
        used_value=used_value,
        next_value=treatments_value(package.price - used_value, left) if left > 0 else None,
        paid=paid,
        owed=max(ZERO, package.price - paid),
        status=status,
    )


def check_not_above_total(package: Package) -> None:
    """After treatments were given back. Someone may have given the same ones back by correcting
    the number, so the karnet would have more than were bought."""
    if package_state(package, dt.date.min).left > package.treatments:
        raise ValidationError(
            {
                "package": [
                    _(
                        "The number of treatments on karnet %(name)s was corrected, so this one "
                        "cannot be given back. Correct the number first."
                    )
                    % {"name": package.name}
                ]
            }
        )


@dataclass
class Balance:
    """What is left of a karnet while treatments are taken from it one by one, before anything is
    saved."""

    package: Package
    left: int
    value_left: Decimal

    @classmethod
    def of(cls, package: Package, day: dt.date) -> Balance:
        state = package_state(package, day)
        return cls(package, state.left, package.price - state.used_value)

    def take(self) -> Decimal:
        value = treatments_value(self.value_left, self.left)
        self.left -= 1
        self.value_left -= value
        return value


def unusable(balance: Balance, day: dt.date) -> str | None:
    """Why the karnet cannot pay for a treatment on ``day``; None when it can."""
    package = balance.package
    if package.ended_at is not None:
        return _("Karnet %(name)s is ended.") % {"name": package.name}
    if balance.left <= 0:
        return _("Karnet %(name)s has no treatments left.") % {"name": package.name}
    if package.valid_until < day:
        return _("Karnet %(name)s expired on %(date)s.") % {
            "name": package.name,
            "date": package.valid_until.strftime("%d.%m.%Y"),
        }
    return None


@dataclass(frozen=True)
class PlannedUse:
    package: Package
    value: Decimal
    number: int  # 3 in "zabieg 3 z 6"
    left: int  # after this one


def plan_uses(
    visits: Iterable[tuple[Booking, dt.date]], only: Collection[int] | None = None
) -> dict[int, PlannedUse]:
    """Which karnet covers which service of the visits, by the visit service's id. The visits take
    their treatments in the given order, so two of them never count on the same last one. ``only``
    limits it to these visit services."""
    visits = list(visits)
    packages = (
        with_counts(Package.objects.filter(client__in={visit.client_id for visit, _day in visits}))
        .filter(ended_at=None)
        .prefetch_related("services")
        .order_by("valid_until", "pk")
    )
    balances = [
        (Balance.of(package, dt.date.min), {service.pk for service in package.services.all()})
        for package in packages
    ]
    planned: dict[int, PlannedUse] = {}
    for visit, day in visits:
        for item in sorted(visit.items.all(), key=lambda item: (item.position, item.pk)):
            if only is not None and item.pk not in only:
                continue
            for balance, services in balances:
                package = balance.package
                if (
                    package.client_id == visit.client_id
                    and item.service_id in services
                    and unusable(balance, day) is None
                ):
                    value = balance.take()
                    number = package.treatments - balance.left
                    planned[item.pk] = PlannedUse(package, value, number, balance.left)
                    break
    return planned


def open_packages(client: Client, day: dt.date) -> CountedPackages:
    """What a checkout can use or take an instalment for, the one ending first on top."""
    mine = with_counts(Package.objects.for_tenant(client.tenant).filter(client=client))
    usable = Q(valid_until__gte=day, used_count__lt=F("treatments"))
    return (
        mine.filter(ended_at=None)
        .filter(usable | Q(paid_total__lt=F("price")))
        .order_by("valid_until", "pk")
    )


def active(packages: CountedPackages, day: dt.date) -> CountedPackages:
    """``PackageStatus.ACTIVE`` as a filter for karnety from ``with_counts``."""
    return packages.filter(ended_at=None, valid_until__gte=day, used_count__lt=F("treatments"))


def ending(packages: CountedPackages, day: dt.date) -> CountedPackages:
    return active(packages, day).filter(valid_until__lte=day + dt.timedelta(days=ENDING_DAYS))


def owing(packages: CountedPackages) -> CountedPackages:
    """Not paid in full, also when used up or expired; nobody owes for one that was ended."""
    return packages.filter(ended_at=None, paid_total__lt=F("price"))


def finished(packages: CountedPackages, day: dt.date) -> CountedPackages:
    return packages.filter(
        Q(ended_at__isnull=False) | Q(valid_until__lt=day) | Q(used_count__gte=F("treatments"))
    )


def fitting(client: Client, day: dt.date, service: Service | None = None) -> CountedPackages:
    """The client's karnety that can pay for the service on that day, or for any service. The one
    ending first is on top: it is the one checkout chooses."""
    mine = with_counts(Package.objects.for_tenant(client.tenant).filter(client=client))
    packages = active(mine, day).order_by("valid_until", "pk")
    if service is not None:
        packages = packages.filter(services=service)
    return packages


def with_booked(packages: CountedPackages) -> CountedPackages:
    """Adds ``booked_count``: the services in the client's open visits that the karnet includes."""
    services = Package.services.through.objects.filter(package=OuterRef(OuterRef("pk")))
    booked = (
        BookingItem.objects.filter(
            booking__client=OuterRef("client"),
            booking__status__in=[BookingStatus.SCHEDULED, BookingStatus.CONFIRMED],
            service__in=services.values("service"),
        )
        .order_by()
        .values("booking__client")
        .annotate(total=Count("pk"))
        .values("total")
    )
    counted: CountedPackages = packages.annotate(
        booked_count=Coalesce(Subquery(booked), 0, output_field=IntegerField())
    )
    return counted


def search(packages: CountedPackages, text: str) -> CountedPackages:
    """Every word is in the client's name, phone or e-mail, or in the karnet's name."""
    for word in text.split():
        found = Q(client__search_text__contains=fold(word)) | Q(name__icontains=word)
        if word.isdigit():
            found |= Q(client__phone__contains=word)
        packages = packages.filter(found)
    return packages


def vat_rates(services: Collection[Service]) -> set[str]:
    return {service.vat_rate for service in services}


def offers_with_mixed_vat(tenant: Tenant, services: Collection[int]) -> list[PackageOffer]:
    """Active kinds with one of the services whose services no longer share a VAT rate."""
    offers = (
        PackageOffer.objects.for_tenant(tenant)
        .filter(is_archived=False, services__in=services)
        .distinct()
        .prefetch_related("services")
    )
    return [offer for offer in offers if len(vat_rates(offer.services.all())) > 1]


def mixed_vat_problem(tenant: Tenant, services: Collection[int]) -> str | None:
    """Why the VAT rates just saved cannot stay; None when they can."""
    mixed = offers_with_mixed_vat(tenant, services)
    if not mixed:
        return None
    return _(
        "All services of a karnet need the same VAT rate. Change the rate of all services of "
        "these kinds of karnety at once: %(names)s."
    ) % {"names": ", ".join(offer.name for offer in mixed)}
