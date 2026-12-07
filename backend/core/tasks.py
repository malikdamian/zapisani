from smtplib import SMTPException

from celery import shared_task
from django.core.mail import send_mail


@shared_task(autoretry_for=(OSError, SMTPException), retry_backoff=True, max_retries=5)
def send_email(subject: str, body: str, to: str) -> None:
    """Send a plain-text e-mail in the background, retrying when the mail server fails."""
    send_mail(subject, body, None, [to])
