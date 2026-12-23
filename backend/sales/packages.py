"""Karnety (PKG-1, DECISIONS.md "Karnety"): what is left of them, what they are worth and which
one fits a visit. Everything is counted from the uses and the sale items."""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db.models import DecimalField, F, IntegerField, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils.translation import gettext as _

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
        paid_total=Coalesce(total(paid, "price"), ZERO, output_field=MONEY),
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


def fitting(client: Client, service: Service, day: dt.date) -> CountedPackages:
    """The client's karnety that can pay for the service on that day, the one ending first on
    top: it is the one checkout chooses."""
    mine = with_counts(Package.objects.for_tenant(client.tenant).filter(client=client))
    return active(mine, day).filter(services=service).order_by("valid_until", "pk")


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
