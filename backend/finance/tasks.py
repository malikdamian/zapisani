from celery import shared_task

from .models import RecurringExpense
from .recurring import create_due_entries


@shared_task
def create_due_recurring_expenses() -> int:
    """Hourly: the entries to confirm that are due, also those missed while the app was down."""
    active = RecurringExpense.objects.filter(is_archived=False, tenant__is_active=True)
    return sum(create_due_entries(recurring) for recurring in active.select_related("tenant"))
