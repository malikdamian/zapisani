"""The free hours of the public page (DECISIONS.md, "Online booking")."""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from zoneinfo import ZoneInfo

from django.utils import timezone

from bookings.free_times import Part, Schedule, load_schedule
from core.models import Tenant
from services.models import Service
from staff.models import StaffMember

from .models import OnlineBookingSettings

STEP = 15


@dataclass(frozen=True)
class Window:
    """When a client may start a visit: from the shortest notice to the last day ahead."""

    earliest: dt.datetime
    first: dt.date
    last: dt.date


def booking_window(settings: OnlineBookingSettings) -> Window:
    zone = ZoneInfo(settings.tenant.time_zone)
    now = timezone.now()
    earliest = now + dt.timedelta(hours=settings.min_notice_hours)
    last = now.astimezone(zone).date() + dt.timedelta(days=settings.max_days_ahead)
    return Window(earliest, min(earliest.astimezone(zone).date(), last), last)


@dataclass(frozen=True)
class OnlineTimes:
    """The free starts of ``people`` for ``services`` done one after another."""

    tenant: Tenant
    window: Window
    services: Sequence[Service]
    people: Sequence[StaffMember]
    # The days to read. The first free day of a person can be anywhere in the window.
    first: dt.date
    last: dt.date

    @cached_property
    def _schedule(self) -> Schedule:
        return load_schedule(self.tenant, self.people, self.first, self.last, self.services)

    @cached_property
    def _parts(self) -> list[Part]:
        return [Part(service, service.duration_minutes or 0) for service in self.services]

    def of(self, person: StaffMember, date: dt.date) -> list[dt.datetime]:
        starts = self._schedule.starts(person, date, self._parts, STEP)
        return [start for start in starts if start >= self.window.earliest]

    def on(self, date: dt.date) -> list[dt.datetime]:
        """When at least one of the people is free."""
        return sorted({start for person in self.people for start in self.of(person, date)})

    def first_free_day(self, person: StaffMember) -> dt.date | None:
        days = (self.last - self.first).days + 1
        dates = (self.first + dt.timedelta(days=number) for number in range(days))
        return next((date for date in dates if self.of(person, date)), None)
