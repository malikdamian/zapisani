"""How long forms and records are kept, and how they are deleted (TRT-8).

They are kept for ``retention_years`` from the client's last visit, and those from before her 18th
birthday at least until the 20th. Nothing disappears by itself: a person deletes what is past that
time. When a client asks to remove her data, her records are deleted and the forms still inside
the time are sealed.
"""

import datetime as dt
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import partial
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from django.db import models, transaction
from django.db.models import Exists, Max, OuterRef, Q
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import ACTIVE_STATUSES, BookingItem
from clients.models import Client
from clients.removal import Person, on_removal
from core.models import Tenant, TenantScopedModel, User
from finance.recurring import tenant_today

from .access import active_withdrawal
from .models import HealthConsentWithdrawal, HealthDataErasure, SignedForm, TreatmentRecord
from .signed_forms import ADULT_AGE, birth_date
from .templates import treatment_settings

logger = logging.getLogger(__name__)

# A claim for an injury to a minor cannot expire earlier than two years after the 18th birthday.
MINOR_KEPT_UNTIL_AGE = 20


@dataclass
class Holding:
    """Everything kept about one client, split by whether its time has passed."""

    last_visit_on: dt.date | None = None
    # The latest day until which the forms inside the time are kept.
    kept_until: dt.date | None = None
    # She signed as a minor and nobody knows her birthday, so the time is not known.
    birth_date_needed: bool = False
    due_forms: list[SignedForm] = field(default_factory=list)
    due_records: list[TreatmentRecord] = field(default_factory=list)
    kept_forms: list[tuple[SignedForm, dt.date]] = field(default_factory=list)


def _day(moment: dt.datetime, tenant: Tenant) -> dt.date:
    return timezone.localdate(moment, timezone=ZoneInfo(tenant.time_zone))


def last_visit_on(tenant: Tenant, clients: Iterable[int]) -> dt.date | None:
    """Also a planned visit: while she comes back, nothing is past its time."""
    ids = list(clients)
    moments = [
        BookingItem.objects.filter(
            booking__client__in=ids, booking__status__in=ACTIVE_STATUSES
        ).aggregate(last=Max("starts_at"))["last"],
        Client.objects.filter(pk__in=ids).aggregate(last=Max("legacy_last_visit_at"))["last"],
    ]
    days = [_day(moment, tenant) for moment in moments if moment]
    signed = SignedForm.objects.filter(client__in=ids).aggregate(last=Max("signed_on"))["last"]
    return max([*days, *([signed] if signed else [])], default=None)


def _birth_date(client: Client, forms: Iterable[SignedForm]) -> dt.date | None:
    if born := birth_date(client):
        return born
    # The card may have lost it since: the forms keep the date from the day of signing.
    texts = [form.content["client"]["birth_date"] for form in forms]
    return next((dt.date.fromisoformat(text) for text in texts if text), None)


def holding(client: Client, ids: Iterable[int] | None = None) -> Holding:
    """``ids``: the client with the records merged into her."""
    tenant = client.tenant
    clients = list(ids or [client.pk])
    today = tenant_today(tenant)
    forms = list(SignedForm.objects.filter(client__in=clients).order_by("pk"))
    records = list(
        TreatmentRecord.objects.filter(item__booking__client__in=clients)
        .select_related("item")
        .order_by("pk")
    )
    found = Holding(last_visit_on=last_visit_on(tenant, clients))
    if found.last_visit_on is None:
        return found
    until = found.last_visit_on + relativedelta(years=treatment_settings(tenant).retention_years)
    born = _birth_date(client, forms)
    minor_form = born is None and any(form.is_minor for form in forms if not form.sealed_at)

    def kept_until(day: dt.date) -> dt.date:
        if born and day < born + relativedelta(years=ADULT_AGE):
            return max(until, born + relativedelta(years=MINOR_KEPT_UNTIL_AGE))
        return until

    for form in forms:
        if form.sealed_until is None and minor_form and form.is_minor:
            found.birth_date_needed = True
            # She was not older than 17, so this is late enough for any birthday.
            latest = form.signed_on + relativedelta(years=MINOR_KEPT_UNTIL_AGE)
            found.kept_forms.append((form, max(until, latest)))
            continue
        end = form.sealed_until or kept_until(form.signed_on)
        if end <= today:
            found.due_forms.append(form)
        else:
            found.kept_forms.append((form, end))
    for record in records:
        if minor_form:
            found.birth_date_needed = True
        elif kept_until(_day(record.item.starts_at, tenant)) <= today:
            found.due_records.append(record)
    found.kept_until = max((end for _form, end in found.kept_forms), default=None)
    return found


# --- What is past its time -----------------------------------------------------------------------


@dataclass
class DueClient:
    client: Client
    last_visit_on: dt.date | None
    forms: int
    records: int
    birth_date_needed: bool


def due_clients(tenant: Tenant) -> list[DueClient]:
    """Clients with something past its time, the longest unseen first."""
    today = tenant_today(tenant)
    limit = today - relativedelta(years=treatment_settings(tenant).retention_years)
    visits = BookingItem.objects.filter(
        booking__client=OuterRef("pk"),
        booking__status__in=ACTIVE_STATUSES,
        # A day more, so the time zone does not matter here; ``holding`` counts exactly.
        starts_at__date__gt=limit + dt.timedelta(days=1),
    )
    forms = SignedForm.objects.filter(client=OuterRef("pk"))
    records = TreatmentRecord.objects.filter(item__booking__client=OuterRef("pk"))
    clients = (
        Client.objects.for_tenant(tenant)
        .filter(Exists(forms) | Exists(records))
        .filter(Q(data_removed_at__isnull=False) | ~Exists(visits))
        .select_related("tenant")
    )
    found = []
    for client in clients:
        held = holding(client)
        # A birthday is asked for only when the time would have passed for an adult.
        waits = (
            held.birth_date_needed
            and held.last_visit_on is not None
            and held.last_visit_on <= limit
        )
        if held.due_forms or held.due_records or waits:
            found.append(
                DueClient(
                    client,
                    held.last_visit_on,
                    len(held.due_forms),
                    len(held.due_records),
                    waits,
                )
            )
    return sorted(found, key=lambda row: (row.last_visit_on or dt.date.min, row.client.pk))


def open_withdrawals(tenant: Tenant) -> list[HealthConsentWithdrawal]:
    """Clients who took the consent back and whose forms or records are still here."""
    forms = SignedForm.objects.filter(client=OuterRef("client"))
    records = TreatmentRecord.objects.filter(item__booking__client=OuterRef("client"))
    rows = (
        HealthConsentWithdrawal.objects.for_tenant(tenant)
        .filter(client__data_removed_at=None)
        .filter(Exists(forms) | Exists(records))
        .select_related("client", "recorded_by")
    )
    return [row for row in rows if active_withdrawal(row.client) == row]


@transaction.atomic
def erase_due(client: Client, user: User) -> HealthDataErasure:
    """Deletes what is past its time. Cannot be undone."""
    client = Client.objects.select_for_update().get(pk=client.pk)
    held = holding(client)
    if not held.due_forms and not held.due_records:
        raise ValidationError({"detail": _("Nothing of this client is past its time.")})
    return _erase_and_log(client, held.due_forms, held.due_records, user)


def _erase_and_log(
    client: Client,
    forms: list[SignedForm],
    records: list[TreatmentRecord],
    user: User | None,
    erased_at: dt.datetime | None = None,
) -> HealthDataErasure:
    row = HealthDataErasure.objects.create(
        tenant=client.tenant,
        client=client,
        forms=[form.pk for form in forms],
        records=[record.pk for record in records],
        erased_at=erased_at or timezone.now(),
        erased_by=user,
    )
    erase(forms)
    erase(records)
    # A warning, like the removal of a client: with a lost database the server log is the only
    # list of what to delete again (docs/client-data-removal.md).
    logger.warning(
        "Health data deleted: tenant %s, client %s, forms %s, records %s",
        client.tenant_id,
        client.pk,
        row.forms,
        row.records,
    )
    return row


@transaction.atomic
def erase_again(
    client: Client, forms: list[int], records: list[int], erased_at: dt.datetime
) -> bool:
    """After a restored backup. False when nothing of it came back."""
    found = list(SignedForm.objects.filter(client=client, pk__in=forms))
    rows = list(TreatmentRecord.objects.filter(item__booking__client=client, pk__in=records))
    if not found and not rows:
        return False
    _erase_and_log(client, found, rows, None, erased_at)
    return True


def erase[M: TenantScopedModel](rows: Iterable[M]) -> None:
    """Deletes the rows with their files and every version in the change history."""
    for row in rows:
        model, pk = type(row), row.pk
        for column in model._meta.concrete_fields:
            if isinstance(column, models.FileField) and (file := getattr(row, column.name)):
                # After the commit: a rolled back deletion must not lose the files.
                transaction.on_commit(partial(file.storage.delete, file.name), robust=True)
        row.delete()
        # Deleting adds a last version to the history, so the history goes after the row.
        model.history.filter(id=pk).delete()


# --- A client who asks to remove her data --------------------------------------------------------


@on_removal
def remove_health_data(person: Person) -> None:
    client = Client.objects.select_related("tenant").get(pk=person.ids[0])
    held = holding(client, person.ids)
    now = timezone.now()
    for form, end in held.kept_forms:
        form.sealed_at = now
        form.sealed_until = end
        form.save()
    # After the sealing: deleting a form empties ``previous`` of the ones that stay.
    erase(held.due_forms)
    erase(TreatmentRecord.objects.filter(item__booking__client__in=person.ids))
