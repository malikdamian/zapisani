"""Opening hours and closed days: when the salon is open (SVC-8).

The schedule (SVC-6) and later the calendar ask ``is_open`` before they accept a time.
"""

import datetime as dt
from collections.abc import Iterable

from core.models import Tenant

from .models import ClosedDay, OpeningHours, ScheduleSettings, Weekday

# A new business: Mon-Fri 8:00-19:00, Sat 9:00-15:00, Sun closed (docs/DECISIONS.md).
DEFAULT_HOURS: dict[int, tuple[dt.time, dt.time, bool]] = {
    **{
        day: (dt.time(8), dt.time(19), False)
        for day in (
            Weekday.MONDAY,
            Weekday.TUESDAY,
            Weekday.WEDNESDAY,
            Weekday.THURSDAY,
            Weekday.FRIDAY,
        )
    },
    Weekday.SATURDAY: (dt.time(9), dt.time(15), False),
    Weekday.SUNDAY: (dt.time(9), dt.time(15), True),
}


def opening_hours(tenant: Tenant) -> list[OpeningHours]:
    """The seven days of the business, created with the defaults the first time."""
    days = {row.weekday: row for row in OpeningHours.objects.for_tenant(tenant)}
    for weekday, (opens_at, closes_at, is_closed) in DEFAULT_HOURS.items():
        if weekday not in days:
            days[weekday] = OpeningHours.objects.create(
                tenant=tenant,
                weekday=weekday,
                opens_at=opens_at,
                closes_at=closes_at,
                is_closed=is_closed,
            )
    return [days[weekday] for weekday in sorted(days)]


def schedule_settings(tenant: Tenant) -> ScheduleSettings:
    settings, _ = ScheduleSettings.objects.get_or_create(tenant=tenant)
    return settings


def is_open(tenant: Tenant, date: dt.date, start: dt.time, end: dt.time) -> bool:
    """Whether the salon is open for the whole of ``start``-``end`` (local time) on ``date``."""
    if ClosedDay.objects.for_tenant(tenant).filter(date=date, is_archived=False).exists():
        return False
    day = next(row for row in opening_hours(tenant) if row.weekday == date.weekday())
    if day.is_closed or day.opens_at is None or day.closes_at is None:
        return False
    return day.opens_at <= start < end <= day.closes_at


def easter(year: int) -> dt.date:
    """Easter Sunday (the anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def polish_holidays(year: int) -> list[tuple[dt.date, str]]:
    """The public holidays (days off work) in Poland, by date."""
    sunday = easter(year)
    days = [
        (dt.date(year, 1, 1), "Nowy Rok"),
        (dt.date(year, 1, 6), "Trzech Króli"),
        (sunday, "Wielkanoc"),
        (sunday + dt.timedelta(days=1), "Poniedziałek Wielkanocny"),
        (dt.date(year, 5, 1), "Święto Pracy"),
        (dt.date(year, 5, 3), "Święto Konstytucji 3 Maja"),
        (sunday + dt.timedelta(days=49), "Zielone Świątki"),
        (sunday + dt.timedelta(days=60), "Boże Ciało"),
        (dt.date(year, 8, 15), "Wniebowzięcie NMP"),
        (dt.date(year, 11, 1), "Wszystkich Świętych"),
        (dt.date(year, 11, 11), "Święto Niepodległości"),
        (dt.date(year, 12, 25), "Boże Narodzenie (pierwszy dzień)"),
        (dt.date(year, 12, 26), "Boże Narodzenie (drugi dzień)"),
    ]
    # Christmas Eve is a day off since 2025.
    if year >= 2025:
        days.append((dt.date(year, 12, 24), "Wigilia"))
    return sorted(days)


def add_closed_days(tenant: Tenant, days: Iterable[tuple[dt.date, str]]) -> list[ClosedDay]:
    """Adds the days that are not on the list yet, archived ones included.

    An archived day means the salon decided to open, so it is not added again.
    """
    known = set(ClosedDay.objects.for_tenant(tenant).values_list("date", flat=True))
    return [
        ClosedDay.objects.create(tenant=tenant, date=date, name=name)
        for date, name in days
        if date not in known
    ]
