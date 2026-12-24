"""Who gets an SMS campaign, why others do not, and what it costs (DECISIONS.md "SMS campaigns").

The preview and the confirmation both use ``plan_campaign``, so the person confirms exactly what
she saw.
"""

import datetime as dt
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from django.db.models import Exists, Max, OuterRef, Q, QuerySet, TextChoices
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from bookings.models import BookingItem, BookingStatus
from clients.merge import on_merge
from clients.models import Client, ConsentPurpose
from clients.visits import with_visit_dates
from core.models import Tenant

from .models import (
    PROMOTION_KINDS,
    AudienceMode,
    Campaign,
    CampaignStatus,
    Channel,
    Message,
    MessageStatus,
    MessagingSettings,
)
from .recipients import Skip, has_consent, recipient_for
from .rendering import SAMPLE_VISIT, empty_variables, render, salon_values
from .sms_text import SmsCount, count_sms, sms_text
from .templates import messaging_settings

# Every campaign and invitation to the next visit ends with it: the client must know how to
# resign.
RESIGNATION = "Rezygnacja: {telefon_salonu}"
# Messages that reached the client or still will; the others do not count towards the limit.
REACHING_STATUSES = (
    MessageStatus.SCHEDULED,
    MessageStatus.SENDING,
    MessageStatus.SENT,
    MessageStatus.DELIVERED,
)


class LastVisit(TextChoices):
    ANY = "any", _("Any time")
    BEFORE = "before", _("More than the given days ago")
    WITHIN = "within", _("In the last given days")


class LeftOut(TextChoices):
    """Why a matching client does not get the SMS. A client has one reason, the first that fits."""

    NO_CONSENT = "no_consent", _("No marketing consent")
    NO_PHONE = "no_phone", _("No phone number")
    RECENT_CAMPAIGN = "recent_campaign", _("Had a promotion recently")
    EXCLUDED = "excluded", _("Left out by hand")
    SAME_PHONE = "same_phone", _("Same phone as another client")


@dataclass(frozen=True)
class Audience:
    """Whom a campaign is for, saved or still being edited."""

    mode: str
    filters: Mapping[str, Any] = field(default_factory=dict)
    picked: Collection[int] = ()
    excluded: Collection[int] = ()


def audience_of(campaign: Campaign) -> Audience:
    return Audience(
        mode=campaign.audience_mode,
        filters=campaign.audience,
        picked={client.pk for client in campaign.picked_clients.all()},
        excluded={client.pk for client in campaign.excluded_clients.all()},
    )


def matching_clients(tenant: Tenant, audience: Audience, now: dt.datetime) -> QuerySet[Client]:
    """The clients the campaign is for, before the consent and phone rules."""
    clients = with_visit_dates(
        Client.objects.for_tenant(tenant).filter(is_archived=False, merged_into__isnull=True)
    )
    if audience.mode == AudienceMode.PICKED:
        return clients.filter(pk__in=audience.picked)

    filters = audience.filters
    last_visit = filters.get("last_visit", LastVisit.ANY)
    if last_visit != LastVisit.ANY:
        # A client who has never been here has no last visit, so she fits neither.
        limit = now - dt.timedelta(days=filters["last_visit_days"])
        older = last_visit == LastVisit.BEFORE
        clients = clients.filter(
            Q(last_visit_at__lt=limit) if older else Q(last_visit_at__gte=limit)
        )
    completed = BookingItem.objects.filter(
        booking__client=OuterRef("pk"), booking__status=BookingStatus.COMPLETED
    )
    services, categories = filters.get("services"), filters.get("categories")
    if services or categories:
        had = Q(service__in=services or []) | Q(service__category__in=categories or [])
        clients = clients.filter(Exists(completed.filter(had)))
    if people := filters.get("staff_members"):
        clients = clients.filter(Exists(completed.filter(staff_member__in=people)))
    if tags := filters.get("tags"):
        tagged = Client.tags.through.objects.filter(clienttag__in=tags).values("client")
        clients = clients.filter(pk__in=tagged)
    if filters.get("no_upcoming_visit"):
        clients = clients.filter(Q(next_visit_at__isnull=True))
    return clients


def recent_promotions(
    tenant: Tenant, planned: dt.datetime, min_days: int
) -> dict[int, dt.datetime]:
    """Clients with another campaign, or an invitation to the next visit, closer than ``min_days``
    to ``planned``, before or after it, and when that one goes."""
    if not min_days:
        return {}
    window = dt.timedelta(days=min_days)
    return dict(
        Message.objects.for_tenant(tenant)
        .filter(kind__in=PROMOTION_KINDS, status__in=REACHING_STATUSES)
        .annotate(moment=Coalesce("sent_at", "due_at"))
        .filter(moment__gt=planned - window, moment__lt=planned + window)
        .order_by()
        .values_list("client")
        .annotate(last=Max("moment"))
    )


def campaign_text(text: str) -> str:
    return f"{text.rstrip()}\n{RESIGNATION}"


@dataclass(frozen=True)
class CampaignSms:
    first_name: str
    text: str
    count: SmsCount


@dataclass(frozen=True)
class PlannedClient:
    client: Client
    reason: LeftOut | None  # None: she gets the SMS
    recent_campaign_at: dt.datetime | None
    sms: CampaignSms | None


@dataclass(frozen=True)
class CampaignPlan:
    clients: list[PlannedClient]
    # For the phone preview: a real recipient's SMS, or a made-up name while there is none.
    sample: CampaignSms
    longest: CampaignSms
    # Without them (e.g. the salon's phone) the campaign cannot go.
    empty_variables: list[str]

    @property
    def receiving(self) -> list[PlannedClient]:
        return [planned for planned in self.clients if planned.reason is None]

    @property
    def left_out(self) -> dict[LeftOut, int]:
        """How many clients each reason leaves out, only the reasons that do."""
        counts = Counter(planned.reason for planned in self.clients)
        return {reason: counts[reason] for reason in LeftOut if counts[reason]}

    @property
    def parts(self) -> int:
        return sum(planned.sms.count.parts for planned in self.clients if planned.sms)


def plan_campaign(
    tenant: Tenant,
    audience: Audience,
    text: str,
    send_at: dt.datetime | None = None,
    now: dt.datetime | None = None,
) -> CampaignPlan:
    now = now or timezone.now()
    settings = messaging_settings(tenant)
    salon = salon_values(tenant, settings)
    recent = recent_promotions(tenant, send_at or now, settings.campaign_min_days)
    picked = audience.mode == AudienceMode.PICKED
    full_text = campaign_text(text)
    phones: set[str] = set()
    clients = []
    for client in matching_clients(tenant, audience, now).prefetch_related("consents"):
        reason = _left_out(client, audience, set() if picked else recent.keys(), phones)
        sms = None
        if reason is None:
            phones.add(client.phone)
            sms = _sms(full_text, client.first_name, salon, settings)
        clients.append(PlannedClient(client, reason, recent.get(client.pk), sms))

    sent = [planned.sms for planned in clients if planned.sms]
    example = _sms(full_text, SAMPLE_VISIT["imie"], salon, settings)
    return CampaignPlan(
        clients=clients,
        sample=sent[0] if sent else example,
        longest=max(sent, key=lambda sms: sms.count.characters, default=example),
        empty_variables=empty_variables(salon, full_text),
    )


def _left_out(
    client: Client, audience: Audience, recent: Collection[int], phones: Collection[str]
) -> LeftOut | None:
    recipient = recipient_for(client, Channel.SMS, purpose=ConsentPurpose.MARKETING)
    if isinstance(recipient, Skip):
        agreed = has_consent(client, Channel.SMS, ConsentPurpose.MARKETING)
        return LeftOut.NO_PHONE if agreed else LeftOut.NO_CONSENT
    if client.pk in recent:
        return LeftOut.RECENT_CAMPAIGN
    if audience.mode == AudienceMode.FILTERS and client.pk in audience.excluded:
        return LeftOut.EXCLUDED
    # Last: a mother left out for another reason does not take the SMS away from her daughter.
    if recipient.address in phones:
        return LeftOut.SAME_PHONE
    return None


def _sms(
    text: str, first_name: str, salon: Mapping[str, str], settings: MessagingSettings
) -> CampaignSms:
    rendered = render(text, {**salon, "imie": first_name})
    sent = sms_text(rendered, settings.strip_diacritics)
    return CampaignSms(first_name=first_name, text=sent, count=count_sms(sent))


@on_merge
def move_messages(kept: Client, merged: Client) -> None:
    """The merged client's messages become the kept client's. A campaign has one message per
    client: when both had one, the second one still waiting does not go."""
    in_campaigns = set(
        Message.objects.filter(client=kept, campaign__isnull=False).values_list(
            "campaign", flat=True
        )
    )
    for message in Message.objects.select_for_update().filter(client=merged):
        if message.campaign_id not in in_campaigns:
            message.client = kept
        elif message.status == MessageStatus.SCHEDULED:
            message.status = MessageStatus.CANCELLED
            message.error = gettext("The client was merged into another one.")
        message.save()


@on_merge
def move_campaign_choices(kept: Client, merged: Client) -> None:
    """A client chosen or left out by hand in a draft stays so under the kept record."""
    drafts = Campaign.objects.filter(tenant=kept.tenant, status=CampaignStatus.DRAFT)
    for campaign in drafts.filter(picked_clients=merged):
        campaign.picked_clients.add(kept)
        campaign.picked_clients.remove(merged)
    for campaign in drafts.filter(excluded_clients=merged):
        campaign.excluded_clients.add(kept)
        campaign.excluded_clients.remove(merged)
