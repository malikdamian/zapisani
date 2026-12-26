"""Removing a client's personal data on her request (RODO-1).

Her visits, sales and payments stay for the accounts, linked to a client without a name. The
values go from the records and from their change history, which would otherwise keep them.
"""

import datetime as dt
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone, translation
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from core.models import Tenant, TenantScopedModel, User

from .models import Client, ClientRemoval
from .text import fold

logger = logging.getLogger(__name__)

EMPTY_VALUES: dict[str, Any] = {
    "last_name": "",
    "phone": "",
    "email": "",
    "extra_contact": "",
    "gender": "",
    "birth_day": None,
    "birth_month": None,
    "birth_year": None,
    "address": "",
    "postal_code": "",
    "city": "",
    "alert": "",
    "notes": "",
    "referral_source": None,
    "referred_by": None,
    "referred_by_text": "",
    "service_discount_pct": Decimal(0),
    "product_discount_pct": Decimal(0),
    "external_id": "",
    "legacy_last_visit_at": None,
    "legacy_last_staff": None,
    "legacy_last_staff_text": "",
    "online_blocked_at": None,
    "online_blocked_by": None,
    "online_block_reason": "",
}


@dataclass
class Person:
    """Whose data is removed: the client and the records merged into her, with every name, phone
    and e-mail they ever had, to find her in texts of other records."""

    tenant: Tenant
    ids: list[int]
    # As sorted words, so "Lis Zofia" is found too.
    full_names: set[tuple[str, ...]] = field(default_factory=set)
    last_names: set[tuple[str, ...]] = field(default_factory=set)
    contacts: set[str] = field(default_factory=set)

    def is_named(self, text: str) -> bool:
        """The text is her first and last name, in any order."""
        return tuple(sorted(_words(text))) in self.full_names

    def is_mentioned(self, text: str) -> bool:
        words = set(_words(text))
        if any(words.issuperset(name) for name in self.last_names):
            return True
        joined = fold(text).replace(" ", "")
        return any(contact in joined for contact in self.contacts)


def _words(text: str) -> list[str]:
    return "".join(char if char.isalnum() else " " for char in fold(text)).split()


type RemovalHook = Callable[[Person], None]

_hooks: list[RemovalHook] = []


def on_removal(hook: RemovalHook) -> RemovalHook:
    """Registers ``hook(person)``, run inside the removal, to clear the texts of an app."""
    _hooks.append(hook)
    return hook


def clear[M: TenantScopedModel](records: QuerySet[M], **values: Any) -> None:
    """Sets the values in the records and in every version the change history keeps of them."""
    model = records.model
    ids = list(records.order_by().values_list("pk", flat=True).distinct())
    # By id: rows found through a nullable relation cannot be locked.
    for record in model._default_manager.filter(pk__in=ids).select_for_update():
        if any(getattr(record, name) != value for name, value in values.items()):
            for name, value in values.items():
                setattr(record, name, value)
            if hasattr(record, "version"):
                # An open form started from the old texts and must not write them back (ADR 008).
                record.version += 1
            record.save()
    clear_history(model, ids, **values)


def clear_history(model: type[TenantScopedModel], ids: Iterable[int], **values: Any) -> None:
    """The one place that changes history: the law asks for it, and keeping the rows still shows
    who changed the record and when."""
    model.history.filter(id__in=ids).update(**values)


@dataclass
class RemovalState:
    """What stops the removal, and what to warn about."""

    planned_visits: int
    visits_to_check_out: int
    unused_vouchers: list[str]
    active_packages: list[str]
    # Forms kept until the end of their time, and the last day of it.
    sealed_forms: int
    sealed_until: dt.date | None
    birth_date_needed: bool

    @property
    def problems(self) -> list[str]:
        found = []
        if self.planned_visits:
            found.append(gettext("The client has a planned visit. Cancel it first."))
        if self.visits_to_check_out:
            found.append(gettext("The client has a visit to check out. Close it first."))
        if self.birth_date_needed:
            found.append(
                gettext(
                    "The client signed a form when she was under 18. Enter her full birth date "
                    "first: it says how long the form is kept."
                )
            )
        return found


def removal_state(client: Client) -> RemovalState:
    # Bookings, sales and treatments depend on clients, so they are imported here, not at the top.
    from bookings.models import Booking
    from bookings.visits import EDITABLE_STATUSES
    from finance.recurring import tenant_today
    from sales.models import Package, Voucher, VoucherStatus
    from sales.packages import active, with_counts
    from sales.vouchers import with_status
    from treatments.retention import holding

    open_visits = Booking.objects.filter(client=client, status__in=EDITABLE_STATUSES)
    planned = open_visits.filter(items__starts_at__gte=timezone.now()).distinct().count()
    today = tenant_today(client.tenant)
    packages = active(with_counts(Package.objects.filter(client=client)), today)
    vouchers = with_status(
        Voucher.objects.filter(
            Q(recipient=client) | Q(buyer=client, recipient=None, recipient_name="")
        ),
        VoucherStatus.ACTIVE,
        today,
    )
    held = holding(client)
    return RemovalState(
        planned_visits=planned,
        visits_to_check_out=open_visits.count() - planned,
        unused_vouchers=list(vouchers.order_by("code").values_list("code", flat=True)),
        active_packages=list(packages.order_by("valid_until", "pk").values_list("name", flat=True)),
        sealed_forms=len(held.kept_forms),
        sealed_until=held.kept_until,
        birth_date_needed=held.birth_date_needed,
    )


def typed_name(client: Client) -> str:
    """What the person types to confirm: the last name, or the first one when there is no other."""
    return client.last_name or client.first_name


def remove_client_data(
    client: Client,
    *,
    requested_on: dt.date,
    user: User | None,
    removed_at: dt.datetime | None = None,
    repeated: bool = False,
) -> Client:
    """Clears the client, the records merged into her and her texts elsewhere. Cannot be undone.

    ``repeated`` after a restored backup: the salon already answered the request, so an open
    visit of the old copy does not stop it.
    """
    moment = removed_at or timezone.now()
    with transaction.atomic():
        client = Client.objects.select_for_update().get(pk=client.pk)
        if client.data_removed_at:
            raise ValidationError({"detail": _("This client's data was already removed.")})
        if client.merged_into_id:
            raise ValidationError({"detail": _("This client was merged into another one.")})
        if not repeated and (problems := removal_state(client).problems):
            raise ValidationError({"detail": problems})
        clients = _with_merged(client)
        person = _person(client.tenant, clients)
        for hook in _hooks:
            hook(person)
        for item in clients:
            code = item.external_id
            _clear_client(item, moment)
            ClientRemoval.objects.create(
                tenant=item.tenant,
                client=item,
                requested_on=requested_on,
                removed_at=moment,
                removed_by=user,
                external_id_hash=code_hashes(item.tenant, code)[0] if code else "",
            )
    # A warning, so the server log keeps the ids: with a lost database they are the only list of
    # removals to repeat on the restored one (docs/client-data-removal.md).
    logger.warning("Client data removed: tenant %s, clients %s", client.tenant_id, person.ids)
    return clients[0]


def _with_merged(client: Client) -> list[Client]:
    found = [client]
    level = [client.pk]
    while level:
        merged = list(Client.objects.select_for_update().filter(merged_into__in=level))
        found += merged
        level = [item.pk for item in merged]
    return found


def _person(tenant: Tenant, clients: list[Client]) -> Person:
    person = Person(tenant, [client.pk for client in clients])
    fields = ("first_name", "last_name", "phone", "email")
    versions = set(Client.history.filter(id__in=person.ids).values_list(*fields))
    versions |= {tuple(getattr(client, name) for name in fields) for client in clients}
    for first_name, last_name, phone, email in versions:
        # A first name alone is shared by many clients.
        if last_name:
            person.full_names.add(tuple(sorted(_words(f"{first_name} {last_name}"))))
            person.last_names.add(tuple(_words(last_name)))
        if phone:
            person.contacts |= {phone, phone.removeprefix("+48")}
        if email:
            person.contacts.add(email.lower())
    return person


def _clear_client(client: Client, moment: dt.datetime) -> None:
    with translation.override(settings.LANGUAGE_CODE):
        values = {"first_name": gettext("Removed client"), **EMPTY_VALUES}
    for name, value in values.items():
        setattr(client, name, value)
    client.is_archived = True
    client.data_removed_at = moment
    client.save()
    client.tags.clear()
    clear_history(Client, [client.pk], **values, search_text="")


@on_removal
def clear_referrals(person: Person) -> None:
    """Her name as the text of who referred another client."""
    history = Client.history.filter(tenant=person.tenant).exclude(id__in=person.ids)
    texts = history.exclude(referred_by_text="").values_list("id", "referred_by_text")
    ids = {pk for pk, text in texts if person.is_named(text)}
    clear(Client.objects.filter(pk__in=ids), referred_by_text="")


def code_hashes(tenant: Tenant, external_id: str) -> list[str]:
    """The Beautymanago code as a keyed hash, first with the current secret key.

    The codes are short numbers, so a hash without a key could be guessed.
    """
    return [
        salted_hmac(
            "clients.removal", f"{tenant.pk}:{external_id}", secret=secret, algorithm="sha256"
        ).hexdigest()
        for secret in (settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS)
    ]


def removed_code_hashes(tenant: Tenant) -> set[str]:
    removals = ClientRemoval.objects.for_tenant(tenant).exclude(external_id_hash="")
    return set(removals.values_list("external_id_hash", flat=True))
