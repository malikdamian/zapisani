"""Treatment records (TRT-7): what was set, used and seen, for one service of a visit."""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from bookings.models import ACTIVE_STATUSES, Booking, BookingItem
from bookings.visits import visit_day
from clients.removal import Person, clear, on_removal
from core.models import Tenant
from finance.recurring import tenant_today

from .blocks import Block, FieldValue
from .models import FormKind, FormTemplate, FormVersion, TreatmentRecord
from .templates import current_version

EARLIER_RECORDS = 20
PRODUCT_SUGGESTIONS = 200
VALUE_LENGTH = 200
TEXT_FIELDS = ("products", "reaction", "notes", "next_time")
_NUMBER = re.compile(r"-?\d{1,9}(\.\d{1,4})?")


class RecordConflict(Exception):
    """Someone saved the record after the form was opened (ADR 008): the API answers 409."""

    def __init__(self, record: TreatmentRecord) -> None:
        super().__init__(record.pk)
        self.record = record


@dataclass
class ItemRecords:
    """What the visit shows for one of its services."""

    item: BookingItem
    # The fields to fill in: of the record when there is one, otherwise of the version in use.
    version: FormVersion | None
    record: TreatmentRecord | None
    # The newest first.
    earlier: list[TreatmentRecord]

    @property
    def last(self) -> TreatmentRecord | None:
        """The record to start from. The same service comes first: "Laser łydki" and "Laser
        pachy" share a template but not the settings."""
        same = (row for row in self.earlier if row.item.service_id == self.item.service_id)
        return next(same, None) or next(iter(self.earlier), None)


def record_versions(tenant: Tenant, services: Iterable[int]) -> dict[int, FormVersion]:
    """The version in use of each service's record template."""
    wanted = set(services)
    templates = (
        FormTemplate.objects.for_tenant(tenant)
        .filter(kind=FormKind.RECORD, is_archived=False, services__in=wanted)
        .distinct()
        .prefetch_related("services", "versions__template")
    )
    found: dict[int, FormVersion] = {}
    for template in templates:
        version = current_version(template)
        if version is not None:
            found |= {service.pk: version for service in template.services.all()}
    return {service: version for service, version in found.items() if service in wanted}


def visit_records(booking: Booking) -> list[ItemRecords]:
    items = list(booking.items.select_related("service", "staff_member"))
    records = {
        record.item_id: record
        for record in TreatmentRecord.objects.filter(item__in=items).select_related(
            "item__service", "item__staff_member", "form_version__template"
        )
    }
    versions = record_versions(booking.tenant, [item.service_id for item in items])
    rows = []
    for item in items:
        record = records.get(item.pk)
        version = record.form_version if record else versions.get(item.service_id)
        rows.append(ItemRecords(item, version, record, earlier_records(booking, item, version)))
    return rows


def earlier_records(
    booking: Booking, item: BookingItem, version: FormVersion | None
) -> list[TreatmentRecord]:
    """The client's records of earlier visits with the same template or of the same service,
    whoever did them. A cancelled or deleted visit did not take place."""
    same = Q(item__service=item.service)
    if version is not None:
        same |= Q(form_version__template=version.template_id)
    return list(
        TreatmentRecord.objects.filter(
            same,
            tenant=booking.tenant,
            item__booking__client=booking.client_id,
            item__booking__status__in=ACTIVE_STATUSES,
            item__starts_at__lt=item.starts_at,
        )
        .exclude(item__booking=booking)
        .select_related("item__service", "item__staff_member", "form_version")
        .order_by("-item__starts_at", "-pk")[:EARLIER_RECORDS]
    )


def _clean_value(field: Block, raw: object) -> str:
    value = " ".join(str(raw).split()) if raw is not None else ""
    if not value:
        if field["required"]:
            raise ValidationError(_("Fill in this field."))
        return ""
    if len(value) > VALUE_LENGTH:
        raise ValidationError(_("Enter up to %(limit)s characters.") % {"limit": VALUE_LENGTH})
    if field["value"] == FieldValue.NUMBER:
        number = value.replace(",", ".").replace(" ", "")
        if not _NUMBER.fullmatch(number):
            raise ValidationError(_("Enter a number."))
        try:
            # "16.50" and "16.5" are the same setting.
            return f"{Decimal(number).normalize():f}"
        except InvalidOperation:
            raise ValidationError(_("Enter a number.")) from None
    if field["value"] == FieldValue.CHOICE and value not in field["choices"]:
        raise ValidationError(_("Choose one of the options."))
    return value


def clean_values(version: FormVersion | None, values: dict[str, Any]) -> list[Block]:
    """The filled-in fields with their labels and units, so the record reads the same after any
    change of the template."""
    problems: dict[str, Any] = {}
    cleaned: list[Block] = []
    for field in version.blocks if version else []:
        try:
            value = _clean_value(field, values.get(field["id"]))
        except ValidationError as error:
            problems[field["id"]] = error.detail
            continue
        if value:
            cleaned.append(
                {
                    "id": field["id"],
                    "label": field["label"],
                    "unit": field["unit"],
                    "value": value,
                    "match": field["match"],
                }
            )
    if problems:
        raise ValidationError({"values": problems})
    return cleaned


def _check_not_empty(record: TreatmentRecord) -> None:
    if not record.values and not any(getattr(record, name) for name in TEXT_FIELDS):
        raise ValidationError({"detail": _("Fill in at least one field.")})


def _version_for(item: BookingItem, sent: FormVersion | None) -> FormVersion | None:
    """The version the person filled in. A newer one approved meanwhile does not take away what
    was typed."""
    current = record_versions(item.tenant, [item.service_id]).get(item.service_id)
    if (
        sent is not None
        and current is not None
        and sent.number is not None
        and sent.template_id == current.template_id
    ):
        return sent
    return current


def create_record(
    item: BookingItem, sent: FormVersion | None, values: dict[str, Any], texts: dict[str, str]
) -> TreatmentRecord:
    with transaction.atomic():
        # Locked like every change of the visit, so its services cannot change meanwhile.
        booking = Booking.objects.select_for_update().get(pk=item.booking_id)
        locked = BookingItem.objects.filter(pk=item.pk, service=item.service_id).first()
        if locked is None:
            raise ValidationError({"detail": _("This service is no longer on the visit.")})
        existing = TreatmentRecord.objects.filter(item=locked).first()
        if existing is not None:
            raise RecordConflict(existing)
        if not booking.is_active:
            raise ValidationError(
                {"detail": _("A visit that did not take place has no treatment record.")}
            )
        if visit_day(booking) > tenant_today(booking.tenant):
            raise ValidationError(
                {"detail": _("The treatment can be recorded from the day of the visit.")}
            )
        version = _version_for(locked, sent)
        record = TreatmentRecord(
            tenant=booking.tenant,
            item=locked,
            form_version=version,
            values=clean_values(version, values),
            **texts,
        )
        _check_not_empty(record)
        record.save()
        return record


@transaction.atomic
def update_record(
    record: TreatmentRecord, number: int, values: dict[str, Any] | None, texts: dict[str, str]
) -> TreatmentRecord:
    """Corrects the record. ``number`` is the version the correction started from."""
    record = TreatmentRecord.objects.select_for_update().get(pk=record.pk)
    if record.version != number:
        raise RecordConflict(record)
    if values is not None:
        record.values = clean_values(record.form_version, values)
    for name, value in texts.items():
        setattr(record, name, value)
    _check_not_empty(record)
    record.version += 1
    record.save()
    return record


def product_suggestions(tenant: Tenant) -> list[str]:
    """Products typed before, the most used first. The same product in other letter case is one."""
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    texts = (
        TreatmentRecord.objects.for_tenant(tenant)
        .exclude(products="")
        .order_by("-pk")
        .values_list("products", flat=True)
    )
    for text in texts[:2000]:
        for name in split_products(text):
            key = name.casefold()
            names.setdefault(key, name)
            counts[key] += 1
    return [names[key] for key, _count in counts.most_common(PRODUCT_SUGGESTIONS)]


def split_products(text: str) -> list[str]:
    return [name for name in (part.strip() for part in text.split(",")) if name]


@on_removal
def clear_records(person: Person) -> None:
    clear(
        TreatmentRecord.objects.filter(item__booking__client__in=person.ids),
        values=[],
        products="",
        reaction="",
        notes="",
        next_time="",
    )
