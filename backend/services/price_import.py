"""Import of the Beautymanago price list (SVC-3).

The column mapping and the clean-up rules come from the doc "Import danych z Beautymanago -
analiza i mapowanie" and docs/DECISIONS.md. A preview never saves anything; the import itself
runs in one transaction and matches services by their Beautymanago code, so a second import
updates them instead of adding duplicates.
"""

import csv
import io
import math
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import IO, Any

from django.db import transaction
from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _
from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError

from core.models import Tenant
from core.ordering import next_position

from .models import ResourceType, Service, ServiceCategory, ServiceVatRate
from .package_vat import check_package_vat

MAX_IMPORT_SIZE = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 2000
MAX_DURATION = 600
DURATION_STEP = 5
MAX_PRICE = Decimal("999999.99")
NO_CATEGORY = "Bez kategorii"

# Entries of the old price list that are not services (decision of 07.12).
NOT_SERVICES = {"recepcja", "zebranie zespołu", "rolki"}

# Promotion prices in notes are stale (decision of 07.12), e.g. "Cena 600 zł obowiązuje do końca
# października" or "Oferta letnia 400 zł zamiast 500 zł".
PROMOTION = re.compile(r"promocj|oferta|do końca|zamiast|obowiązuje do", re.IGNORECASE)

# Header (lower case, without a unit in brackets) → field. "Tylko jedna usługa w tym samym
# czasie" is left out on purpose.
COLUMNS = {
    "kod": "external_id",
    "kategoria": "category",
    "nazwa": "name",
    "czas": "duration",
    "cena": "price",
    "cena max": "price_max",
    "rezerwacja online": "online",
    "stanowisko": "station",
    "notatka": "note",
    "vat": "vat",
}


class ImportRowStatus(TextChoices):
    NEW = "new", _("new")
    UPDATE = "update", _("update")
    UNCHANGED = "unchanged", _("unchanged")
    DUPLICATE = "duplicate", _("duplicate")
    SKIPPED = "skipped", _("skipped")


class ImportIssue(TextChoices):
    NOT_A_SERVICE = "not_a_service", _("not a service")
    NO_NAME = "no_name", _("no name")
    NO_STATION = "no_station", _("no station")
    UNKNOWN_STATION = "unknown_station", _("unknown station")
    ZERO_PRICE = "zero_price", _("price 0")
    INVALID_PRICE = "invalid_price", _("invalid price")
    INVALID_DURATION = "invalid_duration", _("invalid duration")
    DURATION_ROUNDED = "duration_rounded", _("duration rounded up")
    PRICE_MAX_IGNORED = "price_max_ignored", _("highest price ignored")


class ImportField(TextChoices):
    """What an import can change in a service."""

    NAME = "name", _("name")
    DURATION = "duration_minutes", _("duration (min)")
    PRICE = "price", _("price")
    PRICE_MAX = "price_max", _("highest price")
    VAT_RATE = "vat_rate", _("VAT rate")
    DESCRIPTION = "description", _("description")
    ONLINE = "is_online_bookable", _("available online")
    CODE = "external_id", _("external code")
    STATION = "resource_type", _("station type")
    CATEGORY = "category", _("category")


@dataclass
class ImportChange:
    """A field the import would change, as the API writes its values; None when empty."""

    field: str
    before: str | None
    after: str | None


@dataclass
class ImportRow:
    """One row of the file as it would be imported."""

    number: int
    status: str = ImportRowStatus.NEW
    issues: list[str] = field(default_factory=list)
    external_id: str = ""
    category: str = ""
    name: str = ""
    duration_minutes: int | None = None
    price: Decimal = Decimal("0.00")
    price_max: Decimal | None = None
    vat_rate: str = ServiceVatRate.RATE_23
    station: str = ""
    resource_type: int | None = None
    description: str = ""
    dropped_note: str = ""
    is_online_bookable: bool = False
    service: int | None = None
    duplicate_of: int | None = None
    changes: list[ImportChange] = field(default_factory=list)


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    categories_created: int = 0


def clean(text: Any) -> str:
    """Trims the text and collapses inner spaces ("  Laser   Nd:Yag " → "Laser Nd:Yag")."""
    return " ".join(str(text).split()) if text is not None else ""


def key(text: Any) -> str:
    """Compares names without case and extra spaces."""
    return clean(text).casefold()


# --- Reading the file ----------------------------------------------------------------------------


def read_table(file: IO[bytes], max_rows: int = MAX_IMPORT_ROWS) -> list[list[str]]:
    """The rows of an XLSX file or of a tab-, semicolon- or comma-separated text file.

    The type comes from the content, never from the name.
    """
    data = file.read(MAX_IMPORT_SIZE + 1)
    if len(data) > MAX_IMPORT_SIZE:
        raise ValidationError({"file": [_("The file is larger than 5 MB.")]})
    if data.startswith(b"PK\x03\x04"):
        return _read_xlsx(data, max_rows)
    return _read_text(data, max_rows)


def _read_xlsx(data: bytes, max_rows: int) -> list[list[str]]:
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
        raise ValidationError({"file": [_("This XLSX file cannot be read.")]}) from error
    try:
        sheet = workbook.worksheets[0]
        rows = []
        for values in sheet.iter_rows(values_only=True):
            rows.append([_cell_text(value) for value in values])
            if len(rows) > max_rows + 1:
                break
        return rows
    finally:
        workbook.close()


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _read_text(data: bytes, max_rows: int) -> list[list[str]]:
    if b"\x00" in data[:1024]:
        raise ValidationError({"file": [_("Upload an XLSX, CSV or TSV file.")]})
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Older Polish Windows exports.
        text = data.decode("cp1250", errors="replace")
    first_line = text.split("\n", 1)[0]
    delimiter = "\t" if "\t" in first_line else ";" if ";" in first_line else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = []
    for values in reader:
        rows.append(values)
        if len(rows) > max_rows + 1:
            break
    return rows


def _header_field(header: str) -> str | None:
    name = re.sub(r"\s*\(.*\)$", "", key(header))
    return COLUMNS.get(name)


def parse_rows(table: list[list[str]]) -> list[tuple[int, dict[str, str]]]:
    """(row number in the file, {field: text}) for every non-empty row under the header."""
    start = next((i for i, row in enumerate(table) if any(clean(v) for v in row)), None)
    if start is None:
        raise ValidationError({"file": [_("The file is empty.")]})
    columns = [_header_field(header) for header in table[start]]
    if "name" not in columns:
        raise ValidationError({"file": [_('The file has no "Nazwa" column.')]})
    rows = []
    for index, values in enumerate(table[start + 1 :], start=start + 2):
        # Empty fields at the end of a row are sometimes cut off; they count as empty.
        fields = {
            column: values[i] if i < len(values) else ""
            for i, column in enumerate(columns)
            if column
        }
        if any(clean(value) for value in fields.values()):
            rows.append((index, fields))
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValidationError(
            {"file": [_("The file has more than %(max)d rows.") % {"max": MAX_IMPORT_ROWS}]}
        )
    return rows


# --- Reading the values --------------------------------------------------------------------------


def parse_amount(text: str) -> Decimal | None:
    """ "1 234,50 zł" → Decimal("1234.50"); None when the text is not an amount."""
    compact = re.sub(r"\s|zł|pln", "", text.casefold()).replace(",", ".")
    if not compact:
        return None
    try:
        amount = Decimal(compact).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return amount if Decimal(0) <= amount <= MAX_PRICE else None


def split_note(note: str) -> tuple[str, str]:
    """(description, dropped promotion text) from a Beautymanago note."""
    kept_lines: list[str] = []
    dropped: list[str] = []
    for line in note.replace("\r\n", "\n").split("\n"):
        kept: list[str] = []
        for sentence in re.split(r"(?<=[.!?])\s+", line.strip()):
            if sentence:
                (dropped if PROMOTION.search(sentence) else kept).append(sentence)
        if kept:
            kept_lines.append(" ".join(kept))
    return "\n".join(kept_lines), " ".join(dropped)


def _duration(text: str, row: ImportRow) -> int | None:
    value = clean(text).replace(",", ".")
    if value in ("", "0"):
        return None
    try:
        minutes = Decimal(value)
    except InvalidOperation:
        row.issues.append(ImportIssue.INVALID_DURATION)
        return None
    if minutes <= 0 or minutes > MAX_DURATION:
        row.issues.append(ImportIssue.INVALID_DURATION)
        return None
    rounded = math.ceil(minutes / DURATION_STEP) * DURATION_STEP
    if rounded != minutes:
        row.issues.append(ImportIssue.DURATION_ROUNDED)
    return rounded


def _vat_rate(text: str) -> str:
    value = clean(text).rstrip("%").strip()
    return ServiceVatRate.RATE_8 if value == ServiceVatRate.RATE_8 else ServiceVatRate.RATE_23


# --- Preview -------------------------------------------------------------------------------------


def analyse(tenant: Tenant, rows: Iterable[tuple[int, dict[str, str]]]) -> list[ImportRow]:
    """What the import would do with each row. Saves nothing."""
    active_types = ResourceType.objects.for_tenant(tenant).filter(is_archived=False)
    type_names = {station.pk: station.name for station in active_types}
    station_types = {key(name): pk for pk, name in type_names.items()}
    by_code = {
        service.external_id: service
        for service in Service.objects.for_tenant(tenant)
        .exclude(external_id="")
        .select_related("category", "resource_type")
    }
    by_name = {
        (key(service.category.name), key(service.name)): service
        for service in Service.objects.for_tenant(tenant)
        .filter(is_archived=False)
        .select_related("category", "resource_type")
    }
    categories = {
        key(category.name): category.name for category in ServiceCategory.objects.for_tenant(tenant)
    }
    seen_names: dict[tuple[str, str], int] = {}
    seen_codes: dict[str, int] = {}
    result = []
    for number, fields in rows:
        row = _read_row(number, fields, station_types)
        result.append(row)
        if not row.name:
            row.status = ImportRowStatus.SKIPPED
            row.issues = [ImportIssue.NO_NAME]
            continue
        if key(row.name) in NOT_SERVICES:
            row.status = ImportRowStatus.SKIPPED
            row.issues = [ImportIssue.NOT_A_SERVICE]
            continue
        # Categories that differ only in case or spaces are one; the first spelling stays.
        row.category = categories.setdefault(key(row.category), row.category)
        name_key = (key(row.category), key(row.name))
        first = seen_names.get(name_key) or seen_codes.get(row.external_id)
        if first is not None:
            row.status = ImportRowStatus.DUPLICATE
            row.duplicate_of = first
            continue
        seen_names[name_key] = number
        if row.external_id:
            seen_codes[row.external_id] = number
        existing = by_code.get(row.external_id) or by_name.get(name_key)
        if existing is not None:
            row.service = existing.pk
            # A station assigned in Zapisani stays when the file has none.
            if row.resource_type is None and existing.resource_type_id is not None:
                row.resource_type = existing.resource_type_id
                row.issues = [
                    issue
                    for issue in row.issues
                    if issue not in (ImportIssue.NO_STATION, ImportIssue.UNKNOWN_STATION)
                ]
            row.changes = _changes(existing, row, type_names)
            row.status = ImportRowStatus.UPDATE if row.changes else ImportRowStatus.UNCHANGED
    return result


def _changes(service: Service, row: ImportRow, type_names: dict[int, str]) -> list[ImportChange]:
    """What ``_update`` would save for this row."""
    changes = [
        ImportChange(name, _text(getattr(service, name)), _text(getattr(row, name)))
        for name in SERVICE_FIELDS
        if getattr(service, name) != getattr(row, name)
    ]
    if row.external_id and service.external_id != row.external_id:
        changes.append(ImportChange(ImportField.CODE, _text(service.external_id), row.external_id))
    if row.resource_type is not None and service.resource_type_id != row.resource_type:
        before = service.resource_type.name if service.resource_type else None
        changes.append(ImportChange(ImportField.STATION, before, type_names[row.resource_type]))
    if key(service.category.name) != key(row.category):
        changes.append(ImportChange(ImportField.CATEGORY, service.category.name, row.category))
    return changes


def _text(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value).lower() if isinstance(value, bool) else str(value)


def _read_row(number: int, fields: dict[str, str], station_types: dict[str, int]) -> ImportRow:
    row = ImportRow(
        number=number,
        external_id=clean(fields.get("external_id", ""))[:50],
        category=clean(fields.get("category", ""))[:100] or NO_CATEGORY,
        name=clean(fields.get("name", ""))[:200],
        vat_rate=_vat_rate(fields.get("vat", "")),
        station=clean(fields.get("station", "")),
        is_online_bookable=key(fields.get("online", "")) in ("tak", "t", "1", "yes", "true"),
    )
    row.duration_minutes = _duration(fields.get("duration", ""), row)
    price = parse_amount(fields.get("price", ""))
    if price is None and clean(fields.get("price", "")):
        row.issues.append(ImportIssue.INVALID_PRICE)
    row.price = price or Decimal("0.00")
    if not row.price:
        row.issues.append(ImportIssue.ZERO_PRICE)
    if clean(fields.get("price_max", "")):
        price_max = parse_amount(fields.get("price_max", ""))
        if price_max is not None and price_max > row.price:
            row.price_max = price_max
        elif price_max != row.price:
            row.issues.append(ImportIssue.PRICE_MAX_IGNORED)
    row.description, row.dropped_note = split_note(fields.get("note", ""))
    if row.station:
        row.resource_type = station_types.get(key(row.station))
        if row.resource_type is None:
            row.issues.append(ImportIssue.UNKNOWN_STATION)
    elif station_types:
        row.issues.append(ImportIssue.NO_STATION)
    return row


# --- Import --------------------------------------------------------------------------------------

SERVICE_FIELDS = (
    "name",
    "duration_minutes",
    "price",
    "price_max",
    "vat_rate",
    "description",
    "is_online_bookable",
)


def apply_import(tenant: Tenant, rows: list[dict[str, Any]]) -> ImportReport:
    """Creates or updates the services in one transaction.

    ``rows`` are validated: unique names per category and unique codes, station types of the
    tenant. A service is found by its code, otherwise by its category and name.
    """
    report = ImportReport()
    updated: list[int] = []
    with transaction.atomic():
        categories = {
            key(category.name): category
            for category in ServiceCategory.objects.for_tenant(tenant).select_for_update()
        }
        services = Service.objects.for_tenant(tenant).select_for_update()
        by_code = {service.external_id: service for service in services.exclude(external_id="")}
        for row in rows:
            category = categories.get(key(row["category"]))
            if category is None:
                category = ServiceCategory.objects.create(
                    tenant=tenant,
                    name=row["category"],
                    position=next_position(ServiceCategory.objects.for_tenant(tenant)),
                )
                categories[key(category.name)] = category
                report.categories_created += 1
            elif category.is_archived:
                category.is_archived = False
                category.save()
            service = by_code.get(row["external_id"]) if row["external_id"] else None
            if service is None:
                service = (
                    category.services.filter(is_archived=False, name__iexact=row["name"])
                    .order_by("pk")
                    .first()
                )
            _check_name(category, row["name"], service)
            if service is None:
                Service.objects.create(
                    tenant=tenant,
                    category=category,
                    position=next_position(category.services.all()),
                    external_id=row["external_id"],
                    resource_type=row["resource_type"],
                    **{name: row[name] for name in SERVICE_FIELDS},
                )
                report.created += 1
            elif _update(service, category, row):
                report.updated += 1
                updated.append(service.pk)
            else:
                report.unchanged += 1
        check_package_vat(tenant, updated, "rows")
    return report


def _check_name(category: ServiceCategory, name: str, service: Service | None) -> None:
    clash = category.services.filter(is_archived=False, name__iexact=name)
    if service is not None:
        clash = clash.exclude(pk=service.pk)
    if clash.exists():
        raise ValidationError(
            {
                "rows": [
                    _('The category "%(category)s" already has a service named "%(name)s".')
                    % {"category": category.name, "name": name}
                ]
            }
        )


def _update(service: Service, category: ServiceCategory, row: dict[str, Any]) -> bool:
    """Saves the changes, if any; history gets a record only for a real change."""
    changes: dict[str, Any] = {
        name: row[name] for name in SERVICE_FIELDS if getattr(service, name) != row[name]
    }
    if row["external_id"] and service.external_id != row["external_id"]:
        changes["external_id"] = row["external_id"]
    # A station assigned in Zapisani stays when the file has none.
    resource_type: ResourceType | None = row["resource_type"]
    if resource_type is not None and service.resource_type_id != resource_type.pk:
        changes["resource_type"] = resource_type
    if service.category_id != category.pk:
        changes["category"] = category
        changes["position"] = next_position(category.services.all())
    if not changes:
        return False
    for name, value in changes.items():
        setattr(service, name, value)
    service.save()
    return True
