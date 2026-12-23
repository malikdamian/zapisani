"""Raporty (REP-1): people, services, and payments with VAT for a month or a year.

People and services count by the visit's day, like commission; payments count by the sale's
day, like the money in Kasa. Only checkout's sales count, not entries typed into Finance.
"""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.db import models
from django.db.models import Count, Max, Q, QuerySet, Sum
from django.utils.translation import gettext_lazy as _

from bookings.models import BookingItem, BookingStatus
from core.models import Tenant
from sales.models import Sale, SaleItem, SaleItemKind, SaleMethod
from sales.revenue import PREPAID, split
from staff.models import StaffMember

ZERO = Decimal(0)
CENT = Decimal("0.01")
# The column of voucher sales in the payments report: they have no VAT rate of a service.
VOUCHER_SALES = "voucher"
NO_RATE = ""


class PeriodKind(models.TextChoices):
    MONTH = "month", _("Month")
    YEAR = "year", _("Year")


@dataclass(frozen=True)
class Period:
    kind: str
    start: dt.date
    end: dt.date  # the day after the period

    @property
    def last_day(self) -> dt.date:
        return self.end - dt.timedelta(days=1)


def period_of(kind: str, day: dt.date) -> Period:
    if kind == PeriodKind.YEAR:
        return Period(kind, day.replace(month=1, day=1), dt.date(day.year + 1, 1, 1))
    start = day.replace(day=1)
    return Period(kind, start, (start + dt.timedelta(days=32)).replace(day=1))


def average(total: Decimal, count: int) -> Decimal:
    return (total / count).quantize(CENT, ROUND_HALF_UP) if count else ZERO


def last_month(tenant: Tenant, by_visit: bool) -> dt.date | None:
    """The first day of the latest month a report has data for (UX-5): services count on the
    day of the visit (``by_visit``), payments on the day of the checkout."""
    sales = Sale.objects.filter(tenant=tenant, is_voided=False)
    if by_visit:
        sales = sales.filter(items__kind=SaleItemKind.SERVICE)
    latest: dt.date | None = sales.aggregate(latest=Max("performed_on" if by_visit else "date"))[
        "latest"
    ]
    return latest.replace(day=1) if latest else None


def service_items(tenant: Tenant, period: Period) -> QuerySet[SaleItem]:
    return SaleItem.objects.filter(
        sale__tenant=tenant,
        sale__is_voided=False,
        sale__performed_on__gte=period.start,
        sale__performed_on__lt=period.end,
        kind=SaleItemKind.SERVICE,
    )


@dataclass
class PersonRow:
    person: StaffMember | None
    visits: int = 0
    services: int = 0
    revenue: Decimal = ZERO
    commission: Decimal = ZERO
    no_shows: int = 0

    @property
    def average(self) -> Decimal:
        return average(self.revenue, self.visits)


def people_report(tenant: Tenant, period: Period) -> tuple[list[PersonRow], PersonRow]:
    stats = {
        row["staff_member"]: row
        for row in service_items(tenant, period)
        .filter(staff_member__isnull=False)
        .values("staff_member")
        .annotate(
            services=Count("pk"),
            visits=Count("sale", distinct=True, filter=Q(sale__booking__isnull=False)),
            revenue=Sum("price"),
            commission=Sum("commission_amount"),
        )
    }
    zone = ZoneInfo(tenant.time_zone)
    no_shows = {
        row["staff_member"]: row["count"]
        for row in BookingItem.objects.filter(
            booking__tenant=tenant,
            booking__status=BookingStatus.NO_SHOW,
            starts_at__gte=dt.datetime.combine(period.start, dt.time(), zone),
            starts_at__lt=dt.datetime.combine(period.end, dt.time(), zone),
        )
        .values("staff_member")
        .annotate(count=Count("booking", distinct=True))
    }
    people = StaffMember.objects.for_tenant(tenant).filter(pk__in={*stats, *no_shows})
    rows = []
    for person in people:
        row = stats.get(person.pk)
        rows.append(
            PersonRow(
                person=person,
                visits=row["visits"] if row else 0,
                services=row["services"] if row else 0,
                revenue=(row["revenue"] if row else None) or ZERO,
                commission=(row["commission"] if row else None) or ZERO,
                no_shows=no_shows.get(person.pk, 0),
            )
        )
    total = PersonRow(
        person=None,
        visits=sum(row.visits for row in rows),
        services=sum(row.services for row in rows),
        revenue=sum((row.revenue for row in rows), ZERO),
        commission=sum((row.commission for row in rows), ZERO),
        no_shows=sum(row.no_shows for row in rows),
    )
    return rows, total


@dataclass
class ServiceRow:
    service: int | None
    name: str
    category: int | None
    category_name: str
    count: int = 0
    revenue: Decimal = ZERO
    discounts: Decimal = ZERO

    @property
    def average(self) -> Decimal:
        return average(self.revenue, self.count)


def services_report(
    tenant: Tenant, period: Period
) -> tuple[list[ServiceRow], list[ServiceRow], ServiceRow]:
    """Rows per service, grouped by category in the price list's order; then the categories'
    sums and the total."""
    rows = [
        ServiceRow(
            service=row["service"],
            name=row["service__name"],
            category=row["service__category"],
            category_name=row["service__category__name"] or "",
            count=row["count"],
            revenue=row["revenue"] or ZERO,
            discounts=row["discounts"] or ZERO,
        )
        for row in service_items(tenant, period)
        .filter(service__isnull=False)
        .values(
            "service",
            "service__name",
            "service__category",
            "service__category__name",
            "service__category__position",
        )
        .annotate(count=Count("pk"), revenue=Sum("price"), discounts=Sum("discount"))
        .order_by("service__category__position", "service__category", "-revenue", "service__name")
    ]
    categories: dict[int | None, ServiceRow] = {}
    for row in rows:
        group = categories.setdefault(
            row.category, ServiceRow(None, row.category_name, row.category, row.category_name)
        )
        group.count += row.count
        group.revenue += row.revenue
        group.discounts += row.discounts
    total = ServiceRow(
        None,
        "",
        None,
        "",
        count=sum(row.count for row in rows),
        revenue=sum((row.revenue for row in rows), ZERO),
        discounts=sum((row.discounts for row in rows), ZERO),
    )
    return rows, list(categories.values()), total


@dataclass
class MethodRow:
    method: str
    by_rate: dict[str, Decimal] = field(default_factory=dict)

    @property
    def total(self) -> Decimal:
        return sum(self.by_rate.values(), ZERO)


@dataclass
class PaymentsReport:
    rates: list[str]
    methods: list[MethodRow]
    revenue: MethodRow
    vouchers_used: MethodRow
    packages_used: MethodRow
    vouchers_sold_count: int
    vouchers_sold: Decimal


RATE_ORDER = ["23", "8", NO_RATE, VOUCHER_SALES]


def payments_report(tenant: Tenant, period: Period) -> PaymentsReport:
    """Each payment shared over its sale's items by price, so a split payment lands on the
    VAT rates of what it paid for. A karnet pays for one item only."""
    sums: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    sold_count, sold = 0, ZERO
    sales = Sale.objects.filter(
        tenant=tenant, is_voided=False, date__gte=period.start, date__lt=period.end
    ).prefetch_related("items", "payments")
    for sale in sales:
        weights: dict[str, Decimal] = defaultdict(Decimal)
        covered = {
            payment.sale_item_id: payment.amount
            for payment in sale.payments.all()
            if payment.method == SaleMethod.PACKAGE
        }
        for item in sale.items.all():
            if item.pk in covered:
                sums[SaleMethod.PACKAGE][item.vat_rate or NO_RATE] += covered[item.pk]
                continue
            if item.kind == SaleItemKind.VOUCHER:
                weights[VOUCHER_SALES] += item.price
                sold_count += 1
                sold += item.price
            else:
                weights[item.vat_rate or NO_RATE] += item.price
        for payment in sale.payments.all():
            if payment.method == SaleMethod.PACKAGE:
                continue
            for rate, part in split(payment.amount, weights).items():
                sums[payment.method][rate] += part
    used = {rate for parts in sums.values() for rate, amount in parts.items() if amount}
    rates = [rate for rate in RATE_ORDER if rate in used]
    paid = [method for method in SaleMethod.values if method not in PREPAID]
    methods = [
        MethodRow(method, {rate: sums[method].get(rate, ZERO) for rate in rates})
        for method in paid
        if method in sums
    ]
    revenue = MethodRow(
        "", {rate: sum((row.by_rate[rate] for row in methods), ZERO) for rate in rates}
    )
    vouchers, packages = (
        MethodRow(method, {rate: sums[method].get(rate, ZERO) for rate in rates})
        for method in PREPAID
    )
    return PaymentsReport(rates, methods, revenue, vouchers, packages, sold_count, sold)
