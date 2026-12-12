"""An approved payroll month locks the sales of its visits (DECISIONS.md "Pay"), so the pay
written to Finance cannot drift from them."""

import datetime as dt

from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from core.models import Tenant

from .models import PayrollMonth, PayrollStatus


def check_pay_open(tenant: Tenant, performed_on: dt.date) -> None:
    approved = PayrollMonth.objects.for_tenant(tenant).filter(
        month=performed_on.replace(day=1), status=PayrollStatus.APPROVED
    )
    if approved.exists():
        raise ValidationError(
            {
                "sale": [
                    _(
                        "Pay for this month is approved. Reopen it in Wynagrodzenia to change "
                        "the month's sales."
                    )
                ]
            }
        )
