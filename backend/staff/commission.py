"""Commission rates (SVC-5, docs/DECISIONS.md § Pay).

The rate for a service on a date is the most specific row valid then: the service's, then its
category's, then the person's default. A row without a rate sends the service or category back
to the broader rate from its date. No rate at all means 0%.
"""

import datetime as dt
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from core.models import Tenant
from services.models import Service, ServiceCategory

from .models import CommissionRate, StaffMember


def commission_rate(person: StaffMember, service: Service, on_date: dt.date) -> Decimal:
    rows = CommissionRate.objects.filter(staff_member=person, valid_from__lte=on_date)
    for target in (
        Q(service=service),
        Q(category_id=service.category_id, service=None),
        Q(category=None, service=None),
    ):
        latest = rows.filter(target).order_by("-valid_from", "-pk").first()
        if latest is not None and latest.rate is not None:
            return latest.rate
    return Decimal(0)


def set_rate(
    tenant: Tenant,
    person: StaffMember,
    rate: Decimal | None,
    valid_from: dt.date,
    category: ServiceCategory | None = None,
    service: Service | None = None,
) -> tuple[CommissionRate, bool]:
    """Sets the rate from ``valid_from``; a row of that day is changed instead of added.

    Returns the row and whether it is new.
    """
    row = CommissionRate.objects.filter(
        tenant=tenant,
        staff_member=person,
        category=category,
        service=service,
        valid_from=valid_from,
    ).first()
    if row is None:
        row = CommissionRate.objects.create(
            tenant=tenant,
            staff_member=person,
            category=category,
            service=service,
            rate=rate,
            valid_from=valid_from,
        )
        return row, True
    if row.rate != rate:
        row.rate = rate
        row.save()
    return row, False


def set_category_rate(
    tenant: Tenant,
    person: StaffMember,
    category: ServiceCategory,
    rate: Decimal | None,
    valid_from: dt.date,
) -> tuple[CommissionRate, bool]:
    """Sets the rate of a whole category: its services' own rates end on ``valid_from``."""
    with transaction.atomic():
        row, created = set_rate(tenant, person, rate, valid_from, category=category)
        services = Service.objects.for_tenant(tenant).filter(category=category)
        for service in services:
            if _own_rate(person, service, valid_from) is not None:
                set_rate(tenant, person, None, valid_from, service=service)
    return row, created


def _own_rate(person: StaffMember, service: Service, on_date: dt.date) -> Decimal | None:
    latest = (
        CommissionRate.objects.filter(staff_member=person, service=service, valid_from__lte=on_date)
        .order_by("-valid_from", "-pk")
        .first()
    )
    return latest.rate if latest else None
