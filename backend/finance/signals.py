from typing import Any

from django.db.models.signals import post_save
from django.dispatch import receiver

from core.models import Tenant

from .defaults import create_default_expense_categories, create_default_revenue_sources


@receiver(post_save, sender=Tenant, dispatch_uid="finance-default-lists")
def add_default_finance_lists(
    sender: type[Tenant], instance: Tenant, created: bool, raw: bool = False, **kwargs: Any
) -> None:
    """Every way of creating a business (command, admin, tests) gets the default set."""
    if created and not raw:
        create_default_expense_categories(instance)
        create_default_revenue_sources(instance)
