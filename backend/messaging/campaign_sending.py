"""Confirming, stopping and trying out an SMS campaign (DECISIONS.md "SMS campaigns").

Confirming writes one outbox row per client with the final text, so later changes of clients or
filters add nobody. The outbox checks the consent and the campaign again before each SMS.
"""

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError
from simple_history.utils import bulk_create_with_history

from core.models import Tenant, User

from .api import send_test_sms
from .campaigns import CampaignPlan, audience_of, campaign_text, plan_campaign
from .models import (
    Campaign,
    CampaignStatus,
    Channel,
    Message,
    MessageKind,
    MessageStatus,
    MessagingSettings,
)
from .outbox import after_quiet_hours, cancel_all
from .providers import get_sms_provider
from .rendering import (
    SAMPLE_VISIT,
    date_text,
    empty_variables,
    empty_variables_text,
    render,
    salon_values,
    time_text,
)
from .templates import messaging_settings

# So nobody takes the SMS they try out for the real one.
TEST_MARK = "TEST: "


class CampaignChanged(Exception):
    """The recipients are not as many as the person saw before confirming."""

    def __init__(self, plan: CampaignPlan) -> None:
        super().__init__("The recipients changed.")
        self.plan = plan


def confirm_campaign(
    campaign: Campaign, user: User, expected: int, now: dt.datetime | None = None
) -> Campaign:
    """Creates the messages of a draft; ``expected`` is the number of clients the person saw."""
    now = now or timezone.now()
    tenant = campaign.tenant
    # Asked before the locks: SMSAPI may answer slowly. None: it did not answer (the page warns).
    balance = get_sms_provider().account(messaging_settings(tenant).sms_sender).balance
    with transaction.atomic():
        # One confirmation at a time in a salon: two campaigns confirmed together would both
        # miss that the other one goes to the same clients.
        settings = MessagingSettings.objects.select_for_update().get(tenant=tenant)
        campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
        if campaign.status != CampaignStatus.DRAFT:
            raise ValidationError({"detail": _("This promotion is no longer a draft.")})
        _check_text(campaign.text, tenant, settings)
        send_at = _checked_time(campaign.send_at, now, tenant, settings)
        plan = plan_campaign(tenant, audience_of(campaign), campaign.text, campaign.send_at, now)
        if len(plan.receiving) != expected:
            raise CampaignChanged(plan)
        if not plan.receiving:
            raise ValidationError({"detail": _("Nobody would get this promotion.")})
        _check_balance(balance, plan.parts * settings.sms_part_price)
        campaign.status = CampaignStatus.CONFIRMED
        campaign.confirmed_by = user
        campaign.confirmed_at = now
        campaign.estimated_parts = plan.parts
        campaign.save()
        bulk_create_with_history(
            [
                Message(
                    tenant=tenant,
                    client=planned.client,
                    campaign=campaign,
                    kind=MessageKind.CAMPAIGN,
                    channel=Channel.SMS,
                    recipient=planned.client.phone,
                    text=planned.sms.text,
                    parts=planned.sms.count.parts,
                    due_at=send_at,
                    created_by=user,
                )
                for planned in plan.receiving
                if planned.sms is not None
            ],
            Message,
            batch_size=500,
            default_user=user,
        )
    return campaign


def _check_text(text: str, tenant: Tenant, settings: MessagingSettings) -> None:
    if not text.strip():
        raise ValidationError({"text": [_("Write the message.")]})
    if empty := empty_variables(salon_values(tenant, settings), campaign_text(text)):
        raise ValidationError({"text": [empty_variables_text(empty)]})


def _checked_time(
    send_at: dt.datetime | None, now: dt.datetime, tenant: Tenant, settings: MessagingSettings
) -> dt.datetime:
    if send_at is not None and send_at < now:
        raise ValidationError({"send_at": [_("This time has already passed.")]})
    planned = send_at or now
    zone = ZoneInfo(tenant.time_zone)
    allowed = after_quiet_hours(planned, settings, zone)
    if allowed != planned:
        local = allowed.astimezone(zone)
        raise ValidationError(
            {
                "send_at": [
                    _(
                        "Promotions do not go in the quiet hours. The next possible time: "
                        "%(day)s, %(time)s."
                    )
                    % {"day": date_text(local.date()), "time": time_text(local)}
                ]
            }
        )
    return planned


def _check_balance(balance: Decimal | None, cost: Decimal) -> None:
    if balance is not None and balance < cost:
        raise ValidationError(
            {
                "detail": _("The SMSAPI balance is too low: %(missing)s zł are missing.")
                % {"missing": f"{cost - balance:.2f}".replace(".", ",")}
            }
        )


def stop_campaign(campaign: Campaign, user: User) -> Campaign:
    """Cancels what has not gone. A message being sent right now checks the status itself."""
    with transaction.atomic():
        campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
        waiting = Message.objects.filter(
            campaign=campaign, status__in=(MessageStatus.SCHEDULED, MessageStatus.SENDING)
        )
        if campaign.status != CampaignStatus.CONFIRMED or not waiting.exists():
            raise ValidationError({"detail": _("There is nothing left to stop.")})
        campaign.status = CampaignStatus.STOPPED
        campaign.save()
        name = user.get_full_name() or user.email
        cancel_all(
            waiting.filter(status=MessageStatus.SCHEDULED),
            _("Stopped by %(name)s.") % {"name": name},
        )
    return campaign


def send_test(campaign: Campaign, phone: str) -> str:
    """Sends the campaign's text to one number, with a made-up first name."""
    settings = messaging_settings(campaign.tenant)
    _check_text(campaign.text, campaign.tenant, settings)
    values = {**salon_values(campaign.tenant, settings), "imie": SAMPLE_VISIT["imie"]}
    return send_test_sms(phone, TEST_MARK + render(campaign_text(campaign.text), values), settings)
