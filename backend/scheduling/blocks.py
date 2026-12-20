"""Calendar blocks and their repeats (BLK-1, ADR 010).

A repeating block keeps its first occurrence and an RRULE of a small subset. Occurrences are
computed for a range in the salon's time zone, so a meeting at 9:00 stays at 9:00 over a
daylight-saving change; ``CalendarBlockException`` cancels or moves single ones.
"""

import datetime as dt
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from zoneinfo import ZoneInfo

from dateutil import rrule as rr
from django.db import transaction
from django.db.models import Prefetch, Q, QuerySet
from django.utils.translation import gettext as _

from core.models import Tenant
from staff.models import StaffMember

from .models import BlockKind, CalendarBlock, CalendarBlockException

# The seeded kinds of a new business (DECISIONS.md "Calendar blocks"): name, colour, minutes.
# The colours of the mockup "Blokada": soft, so visits stay the strongest colour in a column.
DEFAULT_KINDS: list[tuple[str, str, int | None]] = [
    ("Przerwa", "#C8B6E2", 30),
    ("Zebranie zespołu", "#9AA7B8", 60),
    ("Szkolenie", "#F2C48D", None),
    ("Inne", "#CBD5E1", None),
]

WEEKDAYS = {
    "MO": rr.MO,
    "TU": rr.TU,
    "WE": rr.WE,
    "TH": rr.TH,
    "FR": rr.FR,
    "SA": rr.SA,
    "SU": rr.SU,
}
# dateutil's frequency numbers; its stubs want them as literals.
FREQUENCIES: dict[str, Literal[0, 1, 2, 3, 4, 5, 6]] = {"DAILY": 3, "WEEKLY": 2, "MONTHLY": 1}
POSITIONED_DAY = re.compile(r"^(-1|[1-4])(MO|TU|WE|TH|FR|SA|SU)$")


class RuleError(ValueError):
    """A repeat rule outside the subset of ADR 010; ``message`` is meant for the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Rule:
    freq: str
    weekdays: tuple[str, ...] = ()
    month_day: int | None = None
    # (position, weekday), e.g. (-1, "MO") for the last Monday.
    nth_weekday: tuple[int, str] | None = None
    until: dt.date | None = None

    def text(self) -> str:
        parts = [f"FREQ={self.freq}"]
        if self.weekdays:
            parts.append("BYDAY=" + ",".join(self.weekdays))
        if self.nth_weekday:
            parts.append(f"BYDAY={self.nth_weekday[0]}{self.nth_weekday[1]}")
        if self.month_day is not None:
            parts.append(f"BYMONTHDAY={self.month_day}")
        if self.until:
            parts.append(f"UNTIL={self.until:%Y%m%d}")
        return ";".join(parts)

    def with_until(self, until: dt.date | None) -> Rule:
        return Rule(self.freq, self.weekdays, self.month_day, self.nth_weekday, until)


def parse_rule(text: str) -> Rule:
    """The rule of ``text``, or RuleError naming what is not supported."""
    parts: dict[str, str] = {}
    for part in text.strip().removeprefix("RRULE:").split(";"):
        key, sep, value = part.partition("=")
        if not sep or not value or key.upper() in parts:
            raise RuleError(_("Write the repeat as KEY=VALUE parts separated by semicolons."))
        parts[key.upper()] = value.upper()
    unknown = set(parts) - {"FREQ", "BYDAY", "BYMONTHDAY", "UNTIL"}
    if unknown:
        raise RuleError(
            _("These repeat parts are not supported: %(parts)s.")
            % {"parts": ", ".join(sorted(unknown))}
        )
    until = _until(parts.get("UNTIL"))
    freq = parts.get("FREQ")
    days = parts.get("BYDAY")
    if freq == "DAILY":
        if days or "BYMONTHDAY" in parts:
            raise RuleError(_("A daily repeat takes no days."))
        return Rule("DAILY", until=until)
    if freq == "WEEKLY":
        if "BYMONTHDAY" in parts or not days:
            raise RuleError(_("A weekly repeat needs its weekdays, e.g. BYDAY=MO,TH."))
        weekdays = days.split(",")
        if any(day not in WEEKDAYS for day in weekdays) or len(set(weekdays)) != len(weekdays):
            raise RuleError(_("Give each weekday once, as MO, TU, WE, TH, FR, SA or SU."))
        order = list(WEEKDAYS)
        return Rule("WEEKLY", tuple(sorted(weekdays, key=order.index)), until=until)
    if freq == "MONTHLY":
        if (days and "BYMONTHDAY" in parts) or not (days or "BYMONTHDAY" in parts):
            raise RuleError(
                _("A monthly repeat needs a day number or one weekday with its position.")
            )
        if days:
            match = POSITIONED_DAY.match(days)
            if not match:
                raise RuleError(
                    _(
                        "Give the weekday with its position, e.g. 1MO for the first Monday "
                        "or -1MO for the last one."
                    )
                )
            return Rule("MONTHLY", nth_weekday=(int(match[1]), match[2]), until=until)
        day = parts["BYMONTHDAY"]
        if not day.isdigit() or not 1 <= int(day) <= 31:
            raise RuleError(_("Give a day of the month from 1 to 31."))
        return Rule("MONTHLY", month_day=int(day), until=until)
    raise RuleError(_("A block repeats daily, weekly or monthly."))


def _until(value: str | None) -> dt.date | None:
    if value is None:
        return None
    try:
        return dt.datetime.strptime(value[:8], "%Y%m%d").date()
    except ValueError as error:
        raise RuleError(_("Give the end of the repeat as a date, e.g. UNTIL=20271231.")) from error


@dataclass(frozen=True)
class Occurrence:
    block: CalendarBlock
    # The start the rule gives; it names the occurrence in "this" and "following" changes.
    original_start: dt.datetime
    starts_at: dt.datetime
    ends_at: dt.datetime
    # None for the whole team.
    people: frozenset[int] | None
    moved: bool = False

    def covers(self, person: int) -> bool:
        return self.people is None or person in self.people


def _local_span(block: CalendarBlock, zone: ZoneInfo) -> tuple[dt.datetime, dt.timedelta]:
    """The first start as a wall-clock time and the length on the wall clock."""
    start = block.starts_at.astimezone(zone).replace(tzinfo=None)
    end = block.ends_at.astimezone(zone).replace(tzinfo=None)
    return start, end - start


def _aware(moment: dt.datetime, zone: ZoneInfo) -> dt.datetime:
    return moment.replace(tzinfo=zone).astimezone(dt.UTC)


def _starts(
    block: CalendarBlock, zone: ZoneInfo, first: dt.datetime, last: dt.datetime
) -> list[dt.datetime]:
    """Wall-clock starts of the block between two wall-clock moments (both included)."""
    start, _length = _local_span(block, zone)
    if not block.rrule:
        return [start] if first <= start <= last else []
    rule = parse_rule(block.rrule)
    until = dt.datetime.combine(rule.until, dt.time.max) if rule.until else None
    weekdays: list[rr.weekday] | None = None
    if rule.weekdays:
        weekdays = [WEEKDAYS[day] for day in rule.weekdays]
    elif rule.nth_weekday:
        weekdays = [WEEKDAYS[rule.nth_weekday[1]](rule.nth_weekday[0])]
    recurrence = rr.rrule(
        FREQUENCIES[rule.freq],
        dtstart=start,
        until=until,
        byweekday=weekdays,
        bymonthday=rule.month_day,
    )
    return list(recurrence.between(first, last, inc=True))


def blocks_of(tenant: Tenant) -> QuerySet[CalendarBlock]:
    return (
        CalendarBlock.objects.for_tenant(tenant)
        .filter(is_archived=False)
        .select_related("kind")
        .prefetch_related(
            "staff_members", Prefetch("exceptions", queryset=CalendarBlockException.objects.all())
        )
    )


def occurrences(
    tenant: Tenant,
    start: dt.datetime,
    end: dt.datetime,
    blocks: Iterable[CalendarBlock] | None = None,
) -> list[Occurrence]:
    """Occurrences that overlap [start, end), moved ones where they are now."""
    zone = ZoneInfo(tenant.time_zone)
    if blocks is None:
        blocks = (
            blocks_of(tenant)
            .filter(
                Q(starts_at__lt=end)
                & (Q(ends_at__gt=start) | ~Q(rrule="") | Q(exceptions__isnull=False))
            )
            .distinct()
        )
    result: list[Occurrence] = []
    for block in blocks:
        _first, length = _local_span(block, zone)
        people = (
            None
            if block.whole_team
            else frozenset(person.pk for person in block.staff_members.all())
        )
        exceptions = {row.original_start: row for row in block.exceptions.all()}
        # A wall-clock start this much before the range can still reach into it.
        local_from = start.astimezone(zone).replace(tzinfo=None) - length
        local_to = end.astimezone(zone).replace(tzinfo=None)
        for local in _starts(block, zone, local_from, local_to):
            original = _aware(local, zone)
            if original in exceptions:
                continue
            finish = _aware(local + length, zone)
            if original < end and finish > start:
                result.append(Occurrence(block, original, original, finish, people))
        for row in exceptions.values():
            if row.cancelled or row.starts_at is None or row.ends_at is None:
                continue
            if row.starts_at < end and row.ends_at > start:
                result.append(
                    Occurrence(block, row.original_start, row.starts_at, row.ends_at, people, True)
                )
    result.sort(key=lambda item: (item.starts_at, item.block.pk))
    return result


def is_occurrence(block: CalendarBlock, original_start: dt.datetime, zone: ZoneInfo) -> bool:
    """Whether the rule gives an occurrence that starts at ``original_start``."""
    local = original_start.astimezone(zone).replace(tzinfo=None)
    return local in _starts(block, zone, local, local)


def person_blocks(
    tenant: Tenant, person: StaffMember, start: dt.datetime, end: dt.datetime
) -> list[Occurrence]:
    return [item for item in occurrences(tenant, start, end) if item.covers(person.pk)]


# Kinds


def block_kinds(tenant: Tenant) -> QuerySet[BlockKind]:
    """The business's kinds, seeded the first time (DECISIONS.md "Calendar blocks")."""
    kinds = BlockKind.objects.for_tenant(tenant)
    if not kinds.exists():
        # One by one, so the change history records them (bulk_create skips it).
        for index, (name, color, minutes) in enumerate(DEFAULT_KINDS):
            BlockKind.objects.create(
                tenant=tenant, name=name, color=color, default_minutes=minutes, position=index
            )
    return kinds


# Changes with "Tylko ten", "Ten i następne" and "Wszystkie"

SCOPES = ("this", "following", "all")
TIME_FIELDS = {"starts_at", "ends_at", "all_day"}


def _shift(moment: dt.datetime, old: dt.datetime, new: dt.datetime, zone: ZoneInfo) -> dt.datetime:
    """``moment`` moved by the wall-clock change from ``old`` to ``new``."""
    delta = new.astimezone(zone).replace(tzinfo=None) - old.astimezone(zone).replace(tzinfo=None)
    return _aware(moment.astimezone(zone).replace(tzinfo=None) + delta, zone)


def _copy(block: CalendarBlock, **changes: object) -> CalendarBlock:
    people = list(block.staff_members.all())
    new = CalendarBlock(
        tenant=block.tenant,
        kind=block.kind,
        title=block.title,
        note=block.note,
        starts_at=block.starts_at,
        ends_at=block.ends_at,
        all_day=block.all_day,
        whole_team=block.whole_team,
        rrule=block.rrule,
        created_by=block.created_by,
    )
    people_change = changes.pop("staff_members", None)
    for name, value in changes.items():
        setattr(new, name, value)
    new.save()
    new.staff_members.set(people if people_change is None else people_change)  # type: ignore[arg-type]
    return new


def _apply(block: CalendarBlock, changes: dict[str, object]) -> None:
    people = changes.pop("staff_members", None)
    for name, value in changes.items():
        setattr(block, name, value)
    block.save()
    if people is not None:
        block.staff_members.set(people)  # type: ignore[arg-type]


def _end_before(block: CalendarBlock, original_start: dt.datetime, zone: ZoneInfo) -> None:
    """Ends the repeat the day before ``original_start``; archives the block if nothing is left."""
    day = original_start.astimezone(zone).date()
    if day <= block.starts_at.astimezone(zone).date():
        block.is_archived = True
        block.save()
        return
    rule = parse_rule(block.rrule).with_until(day - dt.timedelta(days=1))
    block.rrule = rule.text()
    block.save()
    block.exceptions.filter(original_start__gte=original_start).delete()


@transaction.atomic
def change_block(
    block: CalendarBlock,
    changes: dict[str, object],
    scope: str,
    original_start: dt.datetime | None,
) -> CalendarBlock:
    """Changes a block; for a repeating one only the occurrence, it and the following ones, or
    all of them. ``changes`` holds the validated fields; times are those of the occurrence."""
    zone = ZoneInfo(block.tenant.time_zone)
    if not block.rrule or scope == "all":
        if block.rrule and original_start is not None and changes.keys() & TIME_FIELDS:
            # The occurrence's new times move the whole series by the same wall-clock change.
            new_start = changes.get("starts_at", original_start)
            assert isinstance(new_start, dt.datetime)
            new_end = changes.get("ends_at")
            changes["starts_at"] = _shift(block.starts_at, original_start, new_start, zone)
            if isinstance(new_end, dt.datetime):
                changes["ends_at"] = changes["starts_at"] + (new_end - new_start)  # type: ignore[operator]
            else:
                changes["ends_at"] = changes["starts_at"] + (block.ends_at - block.starts_at)  # type: ignore[operator]
            block.exceptions.all().delete()
        _apply(block, changes)
        return block
    assert original_start is not None
    if scope == "this":
        if changes.keys() - TIME_FIELDS - {"rrule"}:
            # A single occurrence with another title, kind or people becomes its own block.
            CalendarBlockException.objects.update_or_create(
                tenant=block.tenant,
                block=block,
                original_start=original_start,
                defaults={"cancelled": True, "starts_at": None, "ends_at": None},
            )
            block.save()
            single = _single_start(block, original_start)
            single.update({key: value for key, value in changes.items() if key != "rrule"})
            return _copy(block, rrule="", **single)
        new_start = changes.get("starts_at", original_start)
        assert isinstance(new_start, dt.datetime)
        new_end = changes.get("ends_at", new_start + (block.ends_at - block.starts_at))
        assert isinstance(new_end, dt.datetime)
        CalendarBlockException.objects.update_or_create(
            tenant=block.tenant,
            block=block,
            original_start=original_start,
            defaults={
                "cancelled": False,
                "starts_at": new_start,
                "ends_at": new_end,
            },
        )
        block.save()
        return block
    # "following": the old series ends the day before, a new one starts with the changes.
    old_rule = parse_rule(block.rrule)
    new = _single_start(block, original_start)
    new.update(changes)
    if "rrule" not in changes:
        new["rrule"] = old_rule.text()
    elif new["rrule"] and old_rule.until and not parse_rule(str(new["rrule"])).until:
        new["rrule"] = parse_rule(str(new["rrule"])).with_until(old_rule.until).text()
    later = list(block.exceptions.filter(original_start__gt=original_start))
    _end_before(block, original_start, zone)
    created = _copy(block, is_archived=False, **new)
    for row in later:
        # Single changes after the split stay with the new series when times did not change.
        if not changes.keys() & TIME_FIELDS:
            row.pk = None
            row.block = created
            row.save()
    return created


def _single_start(block: CalendarBlock, original_start: dt.datetime) -> dict[str, object]:
    length = block.ends_at - block.starts_at
    return {"starts_at": original_start, "ends_at": original_start + length}


@transaction.atomic
def delete_block(block: CalendarBlock, scope: str, original_start: dt.datetime | None) -> None:
    """Deletes (archives) a block, or cancels one occurrence or the following ones."""
    zone = ZoneInfo(block.tenant.time_zone)
    if not block.rrule or scope == "all":
        block.is_archived = True
        block.save()
        return
    assert original_start is not None
    if scope == "this":
        CalendarBlockException.objects.update_or_create(
            tenant=block.tenant,
            block=block,
            original_start=original_start,
            defaults={"cancelled": True, "starts_at": None, "ends_at": None},
        )
        block.save()
        return
    _end_before(block, original_start, zone)
