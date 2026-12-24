"""Care sets: the advice before and after a treatment (DECISIONS.md "Care messages")."""

import json
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from core.models import Tenant, User
from services.models import Service

from .models import CareMessage, CareMoment, CareSet, CareSetService, Channel

EXAMPLES = Path(__file__).parent / "data" / "care-examples.pl.json"
MAX_MESSAGES = 5
TIMING_FIELDS = ("moment", "days", "hours")


def in_order(messages: Iterable[CareMessage], with_archived: bool = False) -> list[CareMessage]:
    """As the client gets them: the longest time before the visit first."""
    steps = [CareMoment.BEFORE, CareMoment.WITH_REMINDER, CareMoment.AFTER]
    return sorted(
        (message for message in messages if with_archived or not message.is_archived),
        key=lambda m: (steps.index(CareMoment(m.moment)), -(m.days or 0), m.hours or 0, m.pk),
    )


def add_to_reminder(reminder: str, texts: Iterable[str], channel: str) -> str:
    """The reminder's text with the advice, so the client gets one message instead of two."""
    return (" " if channel == Channel.SMS else "\n\n").join([reminder, *texts])


def check_services(tenant: Tenant, services: Collection[Service], care_set: CareSet | None) -> None:
    """A service belongs to at most one set. Locks the services until the end of the transaction,
    so two people cannot give one service two sets."""
    ids = [service.pk for service in services]
    list(Service.objects.for_tenant(tenant).filter(pk__in=ids).order_by("pk").select_for_update())
    links = CareSetService.objects.filter(service__in=ids).select_related("care_set", "service")
    if care_set is not None:
        links = links.exclude(care_set=care_set)
    if taken := sorted(f"{link.service.name} ({link.care_set.name})" for link in links):
        raise ValidationError(
            {
                "services": [
                    _("These services already have other advice: %(names)s.")
                    % {"names": ", ".join(taken)}
                ]
            }
        )


def save_messages(care_set: CareSet, rows: list[dict[str, Any]]) -> None:
    """Saves the full list of the set's messages: one without an id is new, one left out is
    archived."""
    current = {message.pk: message for message in care_set.messages.filter(is_archived=False)}
    kept = {row["id"] for row in rows if row.get("id")}
    if kept - current.keys():
        raise ValidationError(
            {"messages": [_("Another person deleted a message. Refresh the page.")]}
        )
    for pk, message in current.items():
        if pk not in kept:
            message.is_archived = True
            message.save()
    # The database allows one text with the reminder, so the old one gives its place up first.
    for row in sorted(rows, key=lambda row: bool(row["moment"] == CareMoment.WITH_REMINDER)):
        values = {name: value for name, value in row.items() if name != "id"}
        if not row.get("id"):
            CareMessage.objects.create(tenant=care_set.tenant, care_set=care_set, **values)
            continue
        message = current[row["id"]]
        changed = {name for name, value in values.items() if getattr(message, name) != value}
        if not changed:
            continue
        for name in changed:
            setattr(message, name, values[name])
        if changed.intersection(TIMING_FIELDS):
            message.timing_since = timezone.now()
        message.save()


@transaction.atomic
def approve(care_set: CareSet, user: User) -> None:
    """From now on the set's messages go to clients."""
    care_set = CareSet.objects.select_for_update().get(pk=care_set.pk)
    if care_set.approved_at is not None:
        raise ValidationError({"detail": _("This advice is already approved.")})
    if not care_set.messages.filter(is_archived=False).exists():
        raise ValidationError({"detail": _("Add a message first.")})
    care_set.approved_at = care_set.active_since = timezone.now()
    care_set.approved_by = user
    care_set.is_active = True
    care_set.is_example = False
    care_set.save()


@transaction.atomic
def load_examples(tenant: Tenant) -> None:
    """Adds the example sets that are missing. Nobody has approved them, so they send nothing."""
    # Two clicks at once must not add them twice.
    Tenant.objects.select_for_update().get(pk=tenant.pk)
    data: dict[str, list[dict[str, Any]]] = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    for example in data["sets"]:
        name, key = example["name"], example["key"]
        same = Q(example_key=key) | Q(name__iexact=name)
        if CareSet.objects.for_tenant(tenant).filter(same).exists():
            continue
        care_set = CareSet.objects.create(
            tenant=tenant, name=name, is_example=True, example_key=key
        )
        save_messages(care_set, example["messages"])
