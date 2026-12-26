"""Change history of business models, read from the tables django-simple-history keeps.

``TenantScopedModel`` tracks every business model. This module turns the stored rows into
entries people can read: who changed what and when, with old and new values as text.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django.core.exceptions import ObjectDoesNotExist
from django.db import models
from django.utils import formats, timezone
from django.utils.text import capfirst
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from .models import TenantScopedModel, User


class HistoryAction(models.TextChoices):
    CREATED = "created", _("Created")
    CHANGED = "changed", _("Changed")
    DELETED = "deleted", _("Deleted")


HISTORY_TYPES = {"+": HistoryAction.CREATED, "~": HistoryAction.CHANGED, "-": HistoryAction.DELETED}

HIDDEN_FIELDS = {"id", "tenant", "created_at", "updated_at"}

# The same formats as frontend/src/lib/format.ts.
DATE_FORMAT = "d.m.Y"
DATETIME_FORMAT = "d.m.Y H:i"


# The change reason of rows saved by a client on the public page.
BY_CLIENT = "by_client"
_client_is_saving: ContextVar[bool] = ContextVar("client_is_saving", default=False)


@contextmanager
def changes_by_client() -> Iterator[None]:
    """Everything saved inside belongs to the client in the history, also when somebody from the
    salon is logged in to the same browser."""
    token = _client_is_saving.set(True)
    try:
        yield
    finally:
        _client_is_saving.reset(token)


def mark_client_changes(sender: Any, history_instance: Any, **kwargs: Any) -> None:
    """Receiver of ``pre_create_historical_record``."""
    if _client_is_saving.get():
        history_instance.history_user = None
        history_instance.history_change_reason = BY_CLIENT


@dataclass
class Change:
    field: str
    label: str
    old: str | None
    new: str | None


@dataclass
class HistoryEntry:
    id: int
    date: datetime
    action: HistoryAction
    user: User | None
    changes: list[Change] = field(default_factory=list)
    by_client: bool = False


def history_entries(record: TenantScopedModel) -> list[HistoryEntry]:
    """The record's history, newest first. Saves that changed nothing visible are left out."""
    return entries_from_rows(type(record), record.history.all())


def entries_from_rows(
    model: type[TenantScopedModel], rows: models.QuerySet[Any]
) -> list[HistoryEntry]:
    """``history_entries`` for the history rows of one record, e.g. of a deleted one."""
    entries: list[HistoryEntry] = []
    previous = None
    for row in rows.select_related("history_user").order_by("history_date", "pk"):
        current = row.instance
        action = HISTORY_TYPES[row.history_type]
        changes = describe_changes(
            model, None if action == HistoryAction.CREATED else previous, current
        )
        if row.history_change_reason:
            changes += model.history_reason_changes(row.history_change_reason)
        if changes or action != HistoryAction.CHANGED:
            entries.append(
                HistoryEntry(
                    row.pk,
                    row.history_date,
                    action,
                    row.history_user,
                    changes,
                    by_client=row.history_change_reason == BY_CLIENT,
                )
            )
        previous = current
    return entries[::-1]


def describe_changes(
    model: type[TenantScopedModel], old: TenantScopedModel | None, new: TenantScopedModel
) -> list[Change]:
    """Fields that differ between two versions.

    With no old version (a new record), every field with a value, except yes/no fields that only
    have their default (e.g. "archived: no"), which say nothing about the new record.
    """
    changes = []
    for model_field in model._meta.concrete_fields:
        if (
            model_field.name in HIDDEN_FIELDS
            or model_field.name in model.history_hidden_fields
            or model_field.name in model.history_custom_fields
        ):
            continue
        after = display_value(model_field, new)
        if old is None:
            value = getattr(new, model_field.attname)
            unchanged_flag = isinstance(value, bool) and value == model_field.get_default()
            if after is not None and not unchanged_flag:
                changes.append(Change(model_field.name, _label(model_field), None, after))
        elif getattr(old, model_field.attname) != getattr(new, model_field.attname):
            changes.append(
                Change(
                    model_field.name, _label(model_field), display_value(model_field, old), after
                )
            )
    return changes + model.history_custom_changes(old, new)


def display_value(model_field: models.Field[Any, Any], instance: models.Model) -> str | None:
    value = getattr(instance, model_field.attname)
    if value is None or value == "":
        return None
    if model_field.choices:
        return str(dict(model_field.flatchoices).get(value, value))
    if model_field.is_relation:
        try:
            return str(getattr(instance, model_field.name))
        except ObjectDoesNotExist:
            return f"#{value}"
    if isinstance(value, bool):
        return gettext("Yes") if value else gettext("No")
    if isinstance(value, datetime):
        return formats.date_format(timezone.localtime(value), DATETIME_FORMAT)
    if isinstance(value, date):
        return formats.date_format(value, DATE_FORMAT)
    if isinstance(value, Decimal):
        return formats.number_format(value, decimal_pos=2, use_l10n=True, force_grouping=True)
    return str(value)


def _label(model_field: models.Field[Any, Any]) -> str:
    return capfirst(str(model_field.verbose_name))
