from celery import shared_task

from .outbox import run_outbox


@shared_task
def run_message_outbox() -> tuple[int, int]:
    """Every 5 minutes (ADR 011): creates the due reminders, messages after visits and
    invitations to the next visit, and sends every due message."""
    return run_outbox()
