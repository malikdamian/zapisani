from celery import shared_task

from .outbox import run_outbox, send_one


@shared_task
def run_message_outbox() -> tuple[int, int]:
    """Every 5 minutes (ADR 011): creates the due reminders, messages after visits and
    invitations to the next visit, and sends every due message."""
    return run_outbox()


@shared_task
def send_message_now(pk: int) -> None:
    """For a message somebody is waiting for; otherwise the outbox sends it within 5 minutes."""
    send_one(pk)
