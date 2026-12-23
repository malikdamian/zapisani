"""Import of the Beautymanago client export (CLI-4).

The mapping comes from the doc "Import danych z Beautymanago - analiza i mapowanie" and
docs/DECISIONS.md. Columns are found by the words in their headers, because exports name some of
them differently ("Osoba polecająca" or "Polecona przez"). A preview never saves anything; the
import reads the same file again and applies it in one transaction. Clients are matched by their
Beautymanago code, so importing the same file twice changes nothing the second time.
"""

import csv
import io
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import TextChoices
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from core.models import Tenant, User
from core.ordering import next_position
from services.price_import import clean
from staff.models import StaffMember

from .models import (
    Client,
    ClientConsent,
    ClientSource,
    ClientTag,
    ConsentChannel,
    ConsentPurpose,
    ConsentSource,
    Gender,
)
from .removal import code_hashes, removed_code_hashes
from .text import PLACEHOLDER_PHONE, fold, normalise_phone

MAX_CLIENT_ROWS = 10000
MAX_NAME_WORDS = 3
YES = {"tak", "t", "yes", "y", "1", "x", "true", "prawda"}
TAG_SEPARATORS = re.compile(r"[,;|\n]")
DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
    "%d-%m-%Y %H:%M",
    "%d-%m-%Y",
)
CONSENT_FIELDS = {
    (channel, purpose): f"consent_{channel}_{purpose}"
    for channel in ConsentChannel
    for purpose in ConsentPurpose
}

# (words that must all be in the folded header, field); the first match wins. Name days are
# not imported: they follow from the first name.
COLUMN_RULES: list[tuple[tuple[str, ...], str | None]] = [
    (("imienin",), None),
    (("pocztow",), "postal_code"),
    (("kod",), "external_id"),
    (("dodani",), "created_at"),
    (("imie", "nazwisk"), "name"),
    (("plec",), "gender"),
    (("rok", "urodz"), "birth_year"),
    (("urodz",), "birthday"),
    (("telefon",), "phone"),
    (("kontakt",), "extra_contact"),
    (("skad",), "referral_source"),
    (("rabat", "uslug"), "service_discount"),
    (("rabat", "produkt"), "product_discount"),
    (("grup",), "groups"),
    (("wazn",), "alert"),
    (("notatk",), "notes"),
    (("adres",), "address"),
    (("miejscow",), "city"),
    (("miasto",), "city"),
    (("kolejn",), "next_visit"),
    (("nastepn",), "next_visit"),
    (("pracown",), "last_staff"),
    (("ostatni",), "last_visit"),
    (("polec",), "referred_by"),
    (("mail",), "email"),
]


class ClientImportKind(TextChoices):
    """What happens to a row; the preview counts each row once, in this order."""

    SKIPPED = "skipped", _("skipped")
    UPDATE = "update", _("update")
    SAME_PHONE = "same_phone", _("same phone")
    CHECK = "check", _("to check")
    NEW = "new", _("new")


class ClientImportIssue(TextChoices):
    NO_NAME = "no_name", _("no name")
    DUPLICATE_CODE = "duplicate_code", _("the same code as an earlier row")
    DATA_REMOVED = "data_removed", _("data removed on the client's request")
    NAME_ONE_WORD = "name_one_word", _("only one word in the name")
    NAME_MANY_WORDS = "name_many_words", _("more than three words in the name")
    NO_CONTACT = "no_contact", _("no phone and no e-mail")
    INVALID_PHONE = "invalid_phone", _("invalid phone")
    PLACEHOLDER_PHONE = "placeholder_phone", _("123123123 means no phone")
    INVALID_EMAIL = "invalid_email", _("invalid e-mail")
    INVALID_BIRTHDAY = "invalid_birthday", _("invalid birthday")
    INVALID_DISCOUNT = "invalid_discount", _("invalid discount")
    INVALID_DATE = "invalid_date", _("invalid date")
    SAME_PHONE = "same_phone", _("same phone")
    REFERRER_FOUND = "referrer_found", _("referrer found")
    REFERRER_AS_TEXT = "referrer_as_text", _("referrer kept as text")
    STAFF_AS_TEXT = "staff_as_text", _("last staff member kept as text")
    NEXT_VISIT = "next_visit", _("next visit")


WARNINGS = {
    ClientImportIssue.NAME_ONE_WORD,
    ClientImportIssue.NAME_MANY_WORDS,
    ClientImportIssue.NO_CONTACT,
    ClientImportIssue.INVALID_PHONE,
    ClientImportIssue.INVALID_EMAIL,
    ClientImportIssue.INVALID_BIRTHDAY,
    ClientImportIssue.INVALID_DISCOUNT,
    ClientImportIssue.INVALID_DATE,
}

# Fields copied to the client as they are; an empty value in the file never clears one.
TEXT_FIELDS = (
    "first_name",
    "last_name",
    "phone",
    "email",
    "extra_contact",
    "gender",
    "address",
    "postal_code",
    "city",
    "alert",
    "notes",
    "referred_by_text",
    "legacy_last_staff_text",
)
VALUE_FIELDS = (
    "birth_day",
    "birth_month",
    "birth_year",
    "service_discount_pct",
    "product_discount_pct",
    "legacy_last_visit_at",
)


@dataclass
class Issue:
    code: str
    # The row number or the client the issue points to, e.g. the row with the same phone.
    row: int | None = None
    name: str = ""


@dataclass
class ClientImportRow:
    """One row of the file as it would be imported."""

    number: int
    kind: str = ClientImportKind.NEW
    issues: list[Issue] = field(default_factory=list)
    source_name: str = ""
    source_phone: str = ""
    external_id: str = ""
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    email: str = ""
    extra_contact: str = ""
    gender: str = ""
    birth_day: int | None = None
    birth_month: int | None = None
    birth_year: int | None = None
    address: str = ""
    postal_code: str = ""
    city: str = ""
    alert: str = ""
    notes: str = ""
    referral_source: str = ""
    tags: list[str] = field(default_factory=list)
    consents: dict[str, bool] = field(default_factory=dict)
    service_discount_pct: Decimal | None = None
    product_discount_pct: Decimal | None = None
    created_at: datetime | None = None
    legacy_last_visit_at: datetime | None = None
    legacy_last_staff: int | None = None
    legacy_last_staff_text: str = ""
    referred_by_name: str = ""
    referred_by_text: str = ""
    next_visit: datetime | None = None
    client: int | None = None
    changed_fields: list[str] = field(default_factory=list)

    def note(self, code: str, row: int | None = None, name: str = "") -> None:
        self.issues.append(Issue(code, row, name))

    @property
    def codes(self) -> set[str]:
        return {issue.code for issue in self.issues}


@dataclass
class ClientImportPreview:
    rows: list[ClientImportRow]
    counts: dict[str, int]
    same_phone_rows: int
    next_visits: int


@dataclass
class ClientImportReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    tags_created: int = 0
    sources_created: int = 0


# --- Reading the file ----------------------------------------------------------------------------


def column_field(header: str) -> str | None:
    words = fold(clean(header))
    if "zgod" in words:
        channel = "sms" if "sms" in words else "email" if "mail" in words else None
        purpose = (
            ConsentPurpose.MARKETING
            if any(word in words for word in ("reklam", "marketing", "handlow"))
            else ConsentPurpose.NOTIFICATIONS
            if any(word in words for word in ("powiadom", "przypom"))
            else None
        )
        return f"consent_{channel}_{purpose}" if channel and purpose else None
    for needed, name in COLUMN_RULES:
        if all(word in words for word in needed):
            return name
    return None


def parse_rows(table: list[list[str]]) -> list[tuple[int, dict[str, str]]]:
    """(row number in the file, {field: text}) for every row under the header."""
    start = next((i for i, row in enumerate(table) if any(clean(v) for v in row)), None)
    if start is None:
        raise ValidationError({"file": [_("The file is empty.")]})
    columns = [column_field(header) for header in table[start]]
    if "name" not in columns:
        raise ValidationError(
            {"file": [_('The file has no "Imię i nazwisko" column. Is it the client export?')]}
        )
    rows = []
    for index, values in enumerate(table[start + 1 :], start=start + 2):
        # Empty fields at the end of a row are sometimes cut off; they count as empty.
        fields: dict[str, str] = {}
        for i, column in enumerate(columns):
            if column and column not in fields:
                fields[column] = values[i] if i < len(values) else ""
        if any(clean(value) for value in fields.values()):
            rows.append((index, fields))
    if len(rows) > MAX_CLIENT_ROWS:
        raise ValidationError(
            {"file": [_("The file has more than %(max)d rows.") % {"max": MAX_CLIENT_ROWS}]}
        )
    return rows


# --- Reading the values --------------------------------------------------------------------------


def parse_datetime(text: str, zone: ZoneInfo) -> datetime | None:
    """A date, or a date with a time, in the salon's time zone; None when it is no date."""
    value = clean(text)
    for pattern in DATE_FORMATS:
        try:
            parsed = datetime.strptime(value, pattern)
        except ValueError:
            continue
        return parsed.replace(tzinfo=zone)
    return None


def parse_birthday(text: str) -> tuple[int, int, int | None] | None:
    """(day, month, year) from "14.03", "14-03", "14.03.1990" or "1990-03-14"."""
    value = clean(text)
    found = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})(?:[./-](\d{4}))?", value)
    if found:
        day, month = int(found[1]), int(found[2])
        year = int(found[3]) if found[3] else None
    else:
        iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?: 00:00(?::00)?)?", value)
        if not iso:
            return None
        year, month, day = int(iso[1]), int(iso[2]), int(iso[3])
    try:
        date(year or 2000, month, day)
    except ValueError:
        return None
    return day, month, year


def parse_percent(text: str) -> Decimal | None:
    value = clean(text).rstrip("%").strip().replace(",", ".")
    try:
        percent = Decimal(value).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return percent if Decimal(0) <= percent <= Decimal(100) else None


def split_name(text: str) -> tuple[str, str]:
    """Split at the first space: "Anna Maria Nowak" → ("Anna", "Maria Nowak")."""
    first, _space, last = clean(text).partition(" ")
    return first[:100], last[:100]


def _read_row(
    number: int, fields: dict[str, str], zone: ZoneInfo, staff: dict[str, list[int]]
) -> ClientImportRow:
    def text(name: str) -> str:
        return clean(fields.get(name, ""))

    row = ClientImportRow(number=number, source_name=text("name"), source_phone=text("phone"))
    row.external_id = text("external_id")[:50]
    row.first_name, row.last_name = split_name(row.source_name)
    words = len(row.source_name.split())
    if words == 1:
        row.note(ClientImportIssue.NAME_ONE_WORD)
    elif words > MAX_NAME_WORDS:
        row.note(ClientImportIssue.NAME_MANY_WORDS)

    if row.source_phone:
        try:
            row.phone = normalise_phone(row.source_phone)
        except ValueError:
            row.note(ClientImportIssue.INVALID_PHONE)
        else:
            digits = re.sub(r"\D", "", row.source_phone)
            if not row.phone and digits.endswith(PLACEHOLDER_PHONE.removeprefix("+48")):
                row.note(ClientImportIssue.PLACEHOLDER_PHONE)
    email = text("email").lower()
    if email:
        try:
            validate_email(email)
            row.email = email[:254]
        except DjangoValidationError:
            row.note(ClientImportIssue.INVALID_EMAIL)
    if not row.phone and not row.email:
        row.note(ClientImportIssue.NO_CONTACT)

    row.gender = {"k": Gender.FEMALE, "m": Gender.MALE}.get(fold(text("gender"))[:1], "")
    if text("birthday"):
        birthday = parse_birthday(text("birthday"))
        if birthday is None:
            row.note(ClientImportIssue.INVALID_BIRTHDAY)
        else:
            row.birth_day, row.birth_month, row.birth_year = birthday
    year = text("birth_year")
    if year:
        if year.isdigit() and 1900 <= int(year) <= 2100:
            row.birth_year = int(year)
        else:
            row.note(ClientImportIssue.INVALID_BIRTHDAY)

    row.extra_contact = text("extra_contact")[:200]
    row.address = text("address")[:200]
    row.postal_code = text("postal_code")[:10]
    row.city = text("city")[:100]
    # Notes may span lines; only their ends are trimmed.
    row.alert = fields.get("alert", "").strip()[:1000]
    row.notes = fields.get("notes", "").strip()[:5000]
    row.referral_source = text("referral_source")[:100]
    row.tags = _tags(fields.get("groups", ""))
    for name in CONSENT_FIELDS.values():
        if name in fields:
            row.consents[name] = fold(text(name)) in YES
    for name in ("service_discount", "product_discount"):
        if text(name):
            percent = parse_percent(text(name))
            if percent is None:
                row.note(ClientImportIssue.INVALID_DISCOUNT)
            setattr(row, f"{name}_pct", percent)

    for name in ("created_at", "last_visit", "next_visit"):
        if text(name):
            moment = parse_datetime(text(name), zone)
            if moment is None:
                row.note(ClientImportIssue.INVALID_DATE)
            elif name == "last_visit":
                row.legacy_last_visit_at = moment
            else:
                setattr(row, name, moment)
    if row.next_visit:
        row.note(ClientImportIssue.NEXT_VISIT)

    last_staff = text("last_staff")
    if last_staff:
        matches = staff.get(fold(last_staff), [])
        if len(matches) == 1:
            row.legacy_last_staff = matches[0]
        else:
            row.legacy_last_staff_text = last_staff[:200]
            row.note(ClientImportIssue.STAFF_AS_TEXT)
    row.referred_by_name = text("referred_by")[:200]
    return row


def _tags(text: str) -> list[str]:
    tags: list[str] = []
    for part in TAG_SEPARATORS.split(text):
        name = clean(part)[:50]
        if name and fold(name) not in {fold(tag) for tag in tags}:
            tags.append(name)
    return tags


# --- Preview -------------------------------------------------------------------------------------


def analyse(tenant: Tenant, rows: Iterable[tuple[int, dict[str, str]]]) -> ClientImportPreview:
    """What the import would do with each row. Saves nothing."""
    zone = ZoneInfo(tenant.time_zone)
    staff: dict[str, list[int]] = defaultdict(list)
    for person in StaffMember.objects.for_tenant(tenant):
        staff[fold(f"{person.first_name} {person.last_name}".strip())].append(person.pk)
    clients = list(
        Client.objects.for_tenant(tenant)
        .select_related("referral_source")
        .prefetch_related("tags", "consents")
    )
    by_code = {client.external_id: client for client in clients if client.external_id}
    names: dict[str, list[str]] = defaultdict(list)
    phones: dict[str, str] = {}
    for client in clients:
        if not client.is_archived:
            names[fold(str(client))].append(f"client:{client.pk}")
            if client.phone:
                phones.setdefault(client.phone, str(client))

    removed = removed_code_hashes(tenant)
    result: list[ClientImportRow] = []
    seen_codes: set[str] = set()
    for number, fields in rows:
        row = _read_row(number, fields, zone, staff)
        result.append(row)
        if not row.first_name:
            row.kind = ClientImportKind.SKIPPED
            row.issues = [Issue(ClientImportIssue.NO_NAME)]
            continue
        if row.external_id in seen_codes:
            row.kind = ClientImportKind.SKIPPED
            row.issues = [Issue(ClientImportIssue.DUPLICATE_CODE)]
            continue
        if row.external_id:
            seen_codes.add(row.external_id)
            if removed.intersection(code_hashes(tenant, row.external_id)):
                row.kind = ClientImportKind.SKIPPED
                row.issues = [Issue(ClientImportIssue.DATA_REMOVED)]
                continue
        existing = by_code.get(row.external_id) if row.external_id else None
        if existing is not None:
            row.kind = ClientImportKind.UPDATE
            row.client = existing.pk
            row.changed_fields = changed_fields(existing, row)
        if existing is None:
            names[fold(f"{row.first_name} {row.last_name}".strip())].append(f"row:{number}")
        if row.phone and (existing is None or existing.phone != row.phone):
            other = phones.get(row.phone)
            if other is not None:
                row.note(ClientImportIssue.SAME_PHONE, name=other)
            else:
                phones[row.phone] = f"row:{number}"

    for row in result:
        if row.kind == ClientImportKind.SKIPPED:
            continue
        _match_referrer(row, names)
        for issue in row.issues:
            if issue.code == ClientImportIssue.SAME_PHONE and issue.name.startswith("row:"):
                issue.row, issue.name = int(issue.name.removeprefix("row:")), ""
        if row.kind == ClientImportKind.NEW:
            if ClientImportIssue.SAME_PHONE in row.codes:
                row.kind = ClientImportKind.SAME_PHONE
            elif row.codes & WARNINGS:
                row.kind = ClientImportKind.CHECK

    counts: dict[str, int] = {kind.value: 0 for kind in ClientImportKind}
    for row in result:
        counts[row.kind] += 1
    return ClientImportPreview(
        rows=result,
        counts=counts,
        same_phone_rows=sum(ClientImportIssue.SAME_PHONE in row.codes for row in result),
        next_visits=sum(row.next_visit is not None for row in result),
    )


def _match_referrer(row: ClientImportRow, names: dict[str, list[str]]) -> None:
    """The referrer by name when exactly one client or row matches; otherwise her name as text."""
    if not row.referred_by_name:
        return
    own = {f"row:{row.number}", f"client:{row.client}"}
    matches = [match for match in names.get(fold(row.referred_by_name), []) if match not in own]
    if len(matches) == 1:
        row.note(ClientImportIssue.REFERRER_FOUND, name=row.referred_by_name)
    else:
        row.referred_by_text = row.referred_by_name
        row.note(ClientImportIssue.REFERRER_AS_TEXT, name=row.referred_by_name)


def changed_fields(client: Client, row: ClientImportRow) -> list[str]:
    """The fields an import would change: those the file has and that differ."""
    changed = [
        name
        for name in (*TEXT_FIELDS, *VALUE_FIELDS)
        if getattr(row, name) not in ("", None) and getattr(client, name) != getattr(row, name)
    ]
    if row.legacy_last_staff and client.legacy_last_staff_id != row.legacy_last_staff:
        changed.append("legacy_last_staff")
    source = client.referral_source
    if row.referral_source and (source is None or fold(source.name) != fold(row.referral_source)):
        changed.append("referral_source")
    known_tags = {fold(tag.name) for tag in client.tags.all()}
    if any(fold(tag) not in known_tags for tag in row.tags):
        changed.append("tags")
    if consent_changes(client, row, created=False):
        changed.append("consents")
    return changed


def consent_changes(
    client: Client, row: ClientImportRow, *, created: bool
) -> list[tuple[str, str, bool]]:
    """(channel, purpose, granted) to record from the file.

    An answer recorded in Zapisani is never overwritten; one from an earlier import is, when the
    file says otherwise.
    """
    newest: dict[tuple[str, str], ClientConsent] = {}
    if not created:
        for consent in client.consents.all():
            key = (consent.channel, consent.purpose)
            if key not in newest or consent.recorded_at > newest[key].recorded_at:
                newest[key] = consent
    changes = []
    for (channel, purpose), name in CONSENT_FIELDS.items():
        if name not in row.consents:
            continue
        current = newest.get((channel, purpose))
        if current is not None and (
            current.source != ConsentSource.IMPORT or current.granted == row.consents[name]
        ):
            continue
        changes.append((str(channel), str(purpose), row.consents[name]))
    return changes


# --- Import --------------------------------------------------------------------------------------


def apply_import(
    tenant: Tenant, preview: ClientImportPreview, user: User | None
) -> ClientImportReport:
    """Creates and updates the clients of the preview in one transaction."""
    report = ClientImportReport(skipped=preview.counts[ClientImportKind.SKIPPED])
    now = timezone.now()
    with transaction.atomic():
        tags = {fold(tag.name): tag for tag in ClientTag.objects.for_tenant(tenant)}
        sources = {fold(source.name): source for source in ClientSource.objects.for_tenant(tenant)}
        clients = {
            client.pk: client
            for client in Client.objects.for_tenant(tenant)
            .select_for_update()
            .prefetch_related("tags", "consents")
        }
        by_row: dict[int, Client] = {}
        for row in preview.rows:
            if row.kind == ClientImportKind.SKIPPED:
                continue
            client = clients.get(row.client) if row.client else None
            if client is None:
                client = Client(tenant=tenant)
            changed = client.pk is None
            for name in (*TEXT_FIELDS, *VALUE_FIELDS):
                value = getattr(row, name)
                if value not in ("", None) and getattr(client, name) != value:
                    setattr(client, name, value)
                    changed = True
            if row.external_id and client.external_id != row.external_id:
                client.external_id = row.external_id
                changed = True
            if row.legacy_last_staff and client.legacy_last_staff_id != row.legacy_last_staff:
                client.legacy_last_staff_id = row.legacy_last_staff
                changed = True
            if row.referral_source:
                source = _source(tenant, sources, row.referral_source, report)
                if client.referral_source_id != source.pk:
                    client.referral_source = source
                    changed = True
            created = client.pk is None
            if changed:
                client.save()
            if created and row.created_at:
                # The date added in Beautymanago; created_at is not part of the history.
                Client.objects.filter(pk=client.pk).update(created_at=row.created_at)
                client.created_at = row.created_at
            row_tags = [_tag(tenant, tags, name, report) for name in row.tags]
            known = {tag.pk for tag in client.tags.all()} if not created else set()
            missing = [tag for tag in row_tags if tag.pk not in known]
            if missing:
                client.tags.add(*missing)
                changed = True
            if _import_consents(client, row, user, now, created):
                changed = True
            by_row[row.number] = client
            if created:
                report.created += 1
            elif changed:
                report.updated += 1
            else:
                report.unchanged += 1
        _link_referrers(tenant, preview.rows, by_row)
    return report


def _tag(
    tenant: Tenant, tags: dict[str, ClientTag], name: str, report: ClientImportReport
) -> ClientTag:
    tag = tags.get(fold(name))
    if tag is None:
        tag = ClientTag.objects.create(tenant=tenant, name=name)
        tags[fold(name)] = tag
        report.tags_created += 1
    return tag


def _source(
    tenant: Tenant, sources: dict[str, ClientSource], name: str, report: ClientImportReport
) -> ClientSource:
    source = sources.get(fold(name))
    if source is None:
        source = ClientSource.objects.create(
            tenant=tenant,
            name=name,
            position=next_position(ClientSource.objects.for_tenant(tenant)),
        )
        sources[fold(name)] = source
        report.sources_created += 1
    return source


def _import_consents(
    client: Client, row: ClientImportRow, user: User | None, now: datetime, created: bool
) -> bool:
    """Adds the answers of the file that are new or changed."""
    changes = consent_changes(client, row, created=created)
    for channel, purpose, granted in changes:
        ClientConsent.objects.create(
            tenant=client.tenant,
            client=client,
            channel=channel,
            purpose=purpose,
            granted=granted,
            source=ConsentSource.IMPORT,
            recorded_at=now,
            recorded_by=user,
        )
    return bool(changes)


def _link_referrers(tenant: Tenant, rows: list[ClientImportRow], by_row: dict[int, Client]) -> None:
    """Links "Polecona przez" now that every client of the file exists."""
    names: dict[str, list[Client]] = defaultdict(list)
    for active in Client.objects.for_tenant(tenant).filter(is_archived=False):
        names[fold(str(active))].append(active)
    for row in rows:
        client = by_row.get(row.number)
        if client is None or ClientImportIssue.REFERRER_FOUND not in row.codes:
            continue
        matches = [match for match in names.get(fold(row.referred_by_name), []) if match != client]
        if len(matches) == 1 and client.referred_by_id != matches[0].pk:
            client.referred_by = matches[0]
            client.referred_by_text = ""
            client.save()


# --- Next visits ---------------------------------------------------------------------------------


def next_visits_csv(preview: ClientImportPreview, zone: ZoneInfo) -> bytes:
    """Clients with a next visit in Beautymanago, to book them again at the switch-over."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    headers = [_("Next visit"), _("Client"), _("Phone"), _("Beautymanago code")]
    writer.writerow([capfirst(str(header)) for header in headers])
    rows = sorted(
        (row for row in preview.rows if row.next_visit and row.kind != ClientImportKind.SKIPPED),
        key=lambda row: row.next_visit or datetime.min.replace(tzinfo=zone),
    )
    for row in rows:
        assert row.next_visit is not None
        moment = row.next_visit.astimezone(zone)
        when = moment.strftime("%d.%m.%Y" if moment.time() == time() else "%d.%m.%Y %H:%M")
        name = f"{row.first_name} {row.last_name}".strip()
        writer.writerow([when, name, row.phone, row.external_id])
    return ("﻿" + buffer.getvalue()).encode("utf-8")
