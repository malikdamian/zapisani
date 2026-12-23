from collections.abc import Collection

from rest_framework.exceptions import ValidationError

from core.models import Tenant


def check_package_vat(tenant: Tenant, services: Collection[int], field: str) -> None:
    """After saving the services: refuses VAT rates that differ within an active kind of karnet.
    Runs in the transaction of the save, so refusing takes the change back."""
    # Sales depend on services, so they are imported here, not at the top.
    from sales.packages import mixed_vat_problem

    problem = mixed_vat_problem(tenant, services)
    if problem:
        raise ValidationError({field: [problem]})
