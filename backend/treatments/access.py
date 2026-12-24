"""Who opened health data, and the consent to store it (TRT-8)."""

import datetime as dt

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import Booking
from clients.merge import on_merge
from clients.models import Client
from core.models import User

from .models import (
    AccessKind,
    HealthConsentWithdrawal,
    SensitiveAccess,
    SignedForm,
    TreatmentRecord,
)

# The app reads an open page again, e.g. after a switch to another window. That is one opening.
SAME_OPENING = dt.timedelta(minutes=10)


def log_access(
    user: User,
    client: Client,
    kind: AccessKind,
    *,
    form: SignedForm | None = None,
    record: TreatmentRecord | None = None,
    booking: Booking | None = None,
) -> None:
    opened = {
        "tenant": client.tenant,
        "user": user,
        "client": client,
        "kind": kind,
        "form": form,
        "record": record,
        "booking": booking,
    }
    since = timezone.now() - SAME_OPENING
    if not SensitiveAccess.objects.filter(**opened, created_at__gte=since).exists():
        SensitiveAccess.objects.create(**opened)


def last_form(client: Client) -> SignedForm | None:
    """Her newest form; the consent to store health information is a part of every form."""
    return (
        SignedForm.objects.filter(client=client, voided_at=None)
        .order_by("-signed_at", "-pk")
        .first()
    )


def last_withdrawal(client: Client) -> HealthConsentWithdrawal | None:
    return client.health_consent_withdrawals.select_related("recorded_by").first()


def active_withdrawal(client: Client) -> HealthConsentWithdrawal | None:
    """The withdrawal, unless she signed a form after it."""
    withdrawal, form = last_withdrawal(client), last_form(client)
    if withdrawal and form and form.signed_at > withdrawal.created_at:
        return None
    return withdrawal


@transaction.atomic
def withdraw_consent(client: Client, user: User, day: dt.date) -> HealthConsentWithdrawal:
    client = Client.objects.select_for_update().get(pk=client.pk)
    form = last_form(client)
    if form is None:
        raise ValidationError({"detail": _("The client has not signed any form.")})
    if active_withdrawal(client):
        raise ValidationError({"detail": _("This consent is already withdrawn.")})
    if day < form.signed_on:
        raise ValidationError(
            {"withdrawn_on": [_("The client signed the last form after this day.")]}
        )
    return HealthConsentWithdrawal.objects.create(
        tenant=client.tenant, client=client, withdrawn_on=day, recorded_by=user
    )


@on_merge
def move_log(kept: Client, merged: Client) -> None:
    for model in (SensitiveAccess, HealthConsentWithdrawal):
        for row in model.objects.filter(client=merged):
            row.client = kept
            row.save()
