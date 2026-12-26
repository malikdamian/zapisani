from celery import shared_task
from django.db import transaction
from django.utils import timezone

from clients.removal import clear
from messaging.models import Message, MessageKind

from .models import OnlineRequest, PhoneCheck, RememberedPhone
from .phone_checks import KEPT


@shared_task
def delete_old_phone_checks() -> int:
    """Every night: a number is not kept longer than the check needed it (ADR 017)."""
    now = timezone.now()
    RememberedPhone.objects.filter(expires_at__lte=now).delete()
    OnlineRequest.objects.filter(created_at__lt=now - KEPT).delete()
    with transaction.atomic():
        # The log still counts the SMS and what it cost.
        codes = Message.objects.filter(kind=MessageKind.PHONE_CODE, created_at__lt=now - KEPT)
        clear(codes.exclude(recipient=""), recipient="", error="")
    deleted, _by_model = PhoneCheck.objects.filter(created_at__lt=now - KEPT).delete()
    return deleted
