"""Monthly staff costs (FIN-3): totals and copying the previous month."""

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, QuerySet, Sum, Value
from django.db.models.functions import Coalesce

from core.models import Tenant

from .models import StaffCost


def previous_month(month: date) -> date:
    return (month.replace(day=1) - timedelta(days=1)).replace(day=1)


def staff_cost_totals(costs: QuerySet[StaffCost]) -> dict[str, Decimal]:
    """The sum of each amount and of all of them (``total``).

    Totals of the "Pracownicy" group are always counted from the entries, so nobody is missed.
    """
    zero = Value(Decimal(0), output_field=DecimalField(max_digits=12, decimal_places=2))
    sums = costs.aggregate(
        **{field: Coalesce(Sum(field), zero) for field in StaffCost.AMOUNT_FIELDS}
    )
    return {**sums, "total": sum(sums.values(), Decimal(0))}


@transaction.atomic
def copy_previous_month(tenant: Tenant, month: date) -> int:
    """Give every active person without costs in ``month`` the amounts of the month before.

    Existing entries are never changed. Returns the number of entries created.
    """
    costs = StaffCost.objects.for_tenant(tenant)
    already_entered = costs.filter(month=month).values("staff_member")
    earlier = list(
        costs.filter(month=previous_month(month), staff_member__is_active=True).exclude(
            staff_member__in=already_entered
        )
    )
    for cost in earlier:
        StaffCost.objects.create(
            tenant=tenant,
            staff_member_id=cost.staff_member_id,
            month=month,
            **{field: getattr(cost, field) for field in StaffCost.AMOUNT_FIELDS},
        )
    return len(earlier)
