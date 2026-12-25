"""Revenue entries of a sale (ADR 009): one per revenue source and payment method."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from finance.models import Revenue, RevenueKey, RevenueSource

from .models import Sale, SaleItem, SaleItemKind, SaleMethod, SalePayment

CENT = Decimal("0.01")
ZERO = Decimal(0)
# Their money was counted when the voucher or the karnet was sold.
PREPAID = (SaleMethod.VOUCHER, SaleMethod.PACKAGE)
KIND_SOURCE = {
    SaleItemKind.SERVICE: RevenueKey.TREATMENTS,
    SaleItemKind.ADDON: RevenueKey.TREATMENTS,
    SaleItemKind.PRODUCT: RevenueKey.PRODUCTS,
    SaleItemKind.VOUCHER: RevenueKey.VOUCHERS,
    SaleItemKind.PACKAGE: RevenueKey.PACKAGES,
}


@dataclass(frozen=True)
class RevenuePart:
    source: str
    method: str
    amount: Decimal
    purchase_cost: Decimal | None = None


def split(amount: Decimal, weights: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """``amount`` shared in proportion to ``weights``; the rounding cent goes to the largest
    part, so the parts always add up to ``amount``."""
    total = sum(weights.values(), ZERO)
    if total <= 0:
        return {}
    parts = {
        key: (amount * weight / total).quantize(CENT, rounding=ROUND_HALF_UP)
        for key, weight in weights.items()
        if weight > 0
    }
    largest = max(parts, key=lambda key: (parts[key], weights[key]))
    parts[largest] += amount - sum(parts.values(), ZERO)
    return parts


def revenue_parts(items: Iterable[SaleItem], payments: Iterable[SalePayment]) -> list[RevenuePart]:
    """What each payment brings to each source. Prepaid methods bring nothing; free items and
    services covered by a karnet take no part."""
    payments = list(payments)
    covered = {payment.sale_item_id for payment in payments} - {None}
    prices: dict[str, Decimal] = defaultdict(lambda: ZERO)
    costs: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for item in items:
        if item.pk in covered:
            continue
        source = KIND_SOURCE[SaleItemKind(item.kind)]
        prices[source] += item.price
        if item.purchase_cost is not None:
            costs[source] += item.purchase_cost
    parts: list[RevenuePart] = []
    for payment in payments:
        if payment.method in PREPAID:
            continue
        for key, amount in split(payment.amount, prices).items():
            if amount > 0:
                parts.append(RevenuePart(key, payment.method, amount))
    return _with_costs(parts, costs)


def _with_costs(parts: list[RevenuePart], costs: Mapping[str, Decimal]) -> list[RevenuePart]:
    """Spreads each source's purchase cost over its entries like the money."""
    result = list(parts)
    for source, cost in costs.items():
        indexes = [index for index, part in enumerate(parts) if part.source == source]
        shares = split(cost, {str(index): parts[index].amount for index in indexes})
        for index in indexes:
            part = parts[index]
            result[index] = RevenuePart(part.source, part.method, part.amount, shares[str(index)])
    return result


def write_revenue(sale: Sale) -> list[Revenue]:
    """Creates the sale's revenue entries, dated on its day, with who took the money."""
    sources = {
        source.system_key: source
        for source in RevenueSource.objects.for_tenant(sale.tenant).exclude(system_key="")
    }
    entries = []
    for part in revenue_parts(sale.items.all(), sale.payments.all()):
        entry = Revenue(
            tenant=sale.tenant,
            date=sale.date,
            source=sources[part.source],
            gross_amount=part.amount,
            purchase_cost=part.purchase_cost,
            payment_method=part.method,
            staff_member=sale.received_by,
            created_by=sale.created_by,
            sale=sale,
        )
        entry.save()
        entries.append(entry)
    return entries
