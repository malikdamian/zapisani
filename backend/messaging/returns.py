"""The SMS that invites a client to her next visit (DECISIONS.md "Time for the next visit")."""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass

from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _

from clients.models import Client, ConsentPurpose
from core.models import Tenant

from .campaigns import recent_campaigns
from .models import Channel
from .recipients import Skip, has_consent, recipient_for
from .templates import messaging_settings


class ReturnSmsState(TextChoices):
    AVAILABLE = "available", _("Can be sent")
    NO_CONSENT = "no_consent", _("No marketing consent")
    NO_PHONE = "no_phone", _("No phone number")
    RECENT_CAMPAIGN = "recent_campaign", _("Had a promotion recently")


@dataclass(frozen=True)
class ReturnSms:
    state: ReturnSmsState
    # When the promotion went or will go.
    at: dt.datetime | None = None


def sms_states(
    tenant: Tenant, clients: Collection[Client], now: dt.datetime
) -> dict[int, ReturnSms]:
    """Whether each client can get the SMS, by her id; she needs prefetched consents."""
    recent = recent_campaigns(tenant, now, messaging_settings(tenant).campaign_min_days)
    return {client.pk: _state(client, recent.get(client.pk)) for client in clients}


def _state(client: Client, campaign_at: dt.datetime | None) -> ReturnSms:
    if isinstance(recipient_for(client, Channel.SMS, purpose=ConsentPurpose.MARKETING), Skip):
        agreed = has_consent(client, Channel.SMS, ConsentPurpose.MARKETING)
        return ReturnSms(ReturnSmsState.NO_PHONE if agreed else ReturnSmsState.NO_CONSENT)
    if campaign_at is not None:
        return ReturnSms(ReturnSmsState.RECENT_CAMPAIGN, campaign_at)
    return ReturnSms(ReturnSmsState.AVAILABLE)
