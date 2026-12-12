"""The year's payroll rates. A new year starts from the previous year's row, so the owner's
own values (such as the accident rate) carry over, with what the law changed that year."""

from decimal import Decimal
from typing import Any

from core.models import Tenant

from .calculation import Rates
from .models import PayrollRates

# What the law changed in a year. The minimum wage for 2027: Dz.U. 2026 poz. 1213.
LAW_CHANGES: dict[int, dict[str, Decimal]] = {
    2026: {"minimum_wage": Decimal("4806.00")},
    2027: {"minimum_wage": Decimal("4950.00")},
}

RATE_FIELDS = list(Rates.__dataclass_fields__)


def rates_for(tenant: Tenant, year: int) -> PayrollRates:
    rows = PayrollRates.objects.for_tenant(tenant)
    if row := rows.filter(year=year).first():
        return row
    values: dict[str, Any] = {}
    if previous := rows.filter(year__lt=year).order_by("-year").first():
        values = {name: getattr(previous, name) for name in RATE_FIELDS}
    values |= LAW_CHANGES.get(year, {})
    row, _created = PayrollRates.objects.get_or_create(tenant=tenant, year=year, defaults=values)
    return row
