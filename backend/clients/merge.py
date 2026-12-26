"""Duplicate clients (CLI-5): suggestions and merging two records of the same person.

A merge keeps one client, takes the chosen values from the other, combines tags and consents
(the newest consent wins, because the consent rows move with their dates) and archives the other
with ``merged_into``. It is never automatic.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import combinations

from django.db import transaction
from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from core.models import Tenant

from .models import MERGED_FROM, Client, ClientNotDuplicate
from .text import fold

# Values chosen together on the merge screen: a group of fields comes from one of the clients.
FIELD_GROUPS: dict[str, tuple[str, ...]] = {
    "first_name": ("first_name",),
    "last_name": ("last_name",),
    "phone": ("phone",),
    "email": ("email",),
    "extra_contact": ("extra_contact",),
    "gender": ("gender",),
    "birthday": ("birth_day", "birth_month", "birth_year"),
    "address": ("address", "postal_code", "city"),
    "alert": ("alert",),
    "notes": ("notes",),
    "referral_source": ("referral_source",),
    "referred_by": ("referred_by", "referred_by_text"),
    "discounts": ("service_discount_pct", "product_discount_pct"),
    "external_id": ("external_id",),
    "legacy": ("legacy_last_visit_at", "legacy_last_staff", "legacy_last_staff_text"),
}
MERGE_FIELD_CHOICES = [(name, name) for name in FIELD_GROUPS]
# Phones that differ in this many digits at most look like a typo of one number.
SIMILAR_PHONE_DIGITS = 2

type MergeHook = Callable[[Client, Client], None]

_hooks: list[MergeHook] = []


def on_merge(hook: MergeHook) -> MergeHook:
    """Registers ``hook(kept, merged)``, run inside the merge, e.g. to move the visits."""
    _hooks.append(hook)
    return hook


class DuplicateReason(TextChoices):
    SAME_PHONE = "same_phone", _("same phone")
    SAME_NAME = "same_name", _("same name and a similar phone")


@dataclass
class Suggestion:
    reason: str
    first: Client
    second: Client


def similar_phones(first: str, second: str) -> bool:
    """A missing phone, or two numbers of one length that differ in a digit or two."""
    if not first or not second:
        return True
    return len(first) == len(second) and (
        sum(a != b for a, b in zip(first, second, strict=True)) <= SIMILAR_PHONE_DIGITS
    )


def duplicate_suggestions(tenant: Tenant) -> list[Suggestion]:
    """Pairs of active clients that may be one person, except pairs marked as different."""
    clients = list(Client.objects.for_tenant(tenant).filter(is_archived=False).order_by("pk"))
    dismissed = set(
        ClientNotDuplicate.objects.for_tenant(tenant).values_list("first_id", "second_id")
    )
    found: dict[tuple[int, int], Suggestion] = {}

    def add(reason: str, group: list[Client], check: Callable[[Client, Client], bool]) -> None:
        for first, second in combinations(group, 2):
            pair = (first.pk, second.pk)
            if pair not in dismissed and pair not in found and check(first, second):
                found[pair] = Suggestion(reason, first, second)

    by_phone: dict[str, list[Client]] = defaultdict(list)
    by_name: dict[str, list[Client]] = defaultdict(list)
    for client in clients:
        if client.phone:
            by_phone[client.phone].append(client)
        by_name[fold(str(client))].append(client)
    for group in by_phone.values():
        add(DuplicateReason.SAME_PHONE, group, lambda first, second: True)
    for group in by_name.values():
        add(
            DuplicateReason.SAME_NAME,
            group,
            lambda first, second: similar_phones(first.phone, second.phone),
        )
    return sorted(found.values(), key=lambda item: (fold(str(item.first)), item.first.pk))


def dismiss(tenant: Tenant, first: Client, second: Client) -> None:
    low, high = sorted((first, second), key=lambda client: client.pk)
    ClientNotDuplicate.objects.get_or_create(tenant=tenant, first=low, second=high)


def merge_clients(kept: Client, merged: Client, take: Iterable[str]) -> Client:
    """Moves ``merged`` into ``kept``: the field groups in ``take`` come from ``merged``."""
    if kept.pk == merged.pk:
        raise ValidationError({"other": [_("Choose another client.")]})
    with transaction.atomic():
        locked = Client.objects.select_for_update().in_bulk([kept.pk, merged.pk])
        kept, merged = locked[kept.pk], locked[merged.pk]
        if kept.data_removed_at or merged.data_removed_at:
            raise ValidationError({"other": [_("This client's data was removed.")]})
        if kept.merged_into_id or merged.merged_into_id:
            raise ValidationError({"other": [_("This client was merged into another one.")]})
        groups = set(take)
        for group in groups:
            for name in FIELD_GROUPS[group]:
                setattr(kept, name, getattr(merged, name))
        if merged.online_blocked_at and not kept.online_blocked_at:
            for name in ("online_blocked_at", "online_blocked_by", "online_block_reason"):
                setattr(kept, name, getattr(merged, name))
        if kept.referred_by_id in (kept.pk, merged.pk):
            kept.referred_by = None
        if "external_id" in groups:
            # The code is unique, so the merged client gives it up first.
            merged.external_id = ""
        merged.is_archived = True
        merged.merged_into = kept
        merged.save()
        kept._change_reason = f"{MERGED_FROM}:{merged.pk}"  # type: ignore[attr-defined]
        kept.save()
        kept.tags.add(*merged.tags.all())
        # Every answer moves with its date, so the newest one is the current state of both.
        for consent in merged.consents.all():
            consent.client = kept
            consent.save()
        for referral in Client.objects.filter(referred_by=merged):
            referral.referred_by = None if referral.pk == kept.pk else kept
            referral.save()
        for hook in _hooks:
            hook(kept, merged)
    return kept
