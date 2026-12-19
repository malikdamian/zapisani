"""A salon's message settings and templates.

Both are created with the defaults when they are first needed, like the checkout settings: a
business keeps the default texts (which may still change) until it opens or uses them.
"""

from core.models import Tenant

from .defaults import DEFAULT_TEMPLATES
from .models import MessageTemplate, MessagingSettings

DEFAULTS = {(default["kind"], default["channel"]): default for default in DEFAULT_TEMPLATES}


def messaging_settings(tenant: Tenant) -> MessagingSettings:
    settings, _created = MessagingSettings.objects.get_or_create(tenant=tenant)
    return settings


def template_for(tenant: Tenant, kind: str, channel: str) -> MessageTemplate:
    default = DEFAULTS[(kind, channel)]
    template, _created = MessageTemplate.objects.get_or_create(
        tenant=tenant,
        kind=kind,
        channel=channel,
        defaults={"subject": default["subject"], "text": default["text"]},
    )
    return template


def create_default_templates(tenant: Tenant) -> None:
    """Adds the templates the business does not have yet; its own texts stay as they are."""
    existing = set(MessageTemplate.objects.for_tenant(tenant).values_list("kind", "channel"))
    for kind, channel in DEFAULTS:
        if (kind, channel) not in existing:
            template_for(tenant, kind, channel)
