"""When a client should come back: the day of the visit plus the interval of its service."""

import datetime as dt
from dataclasses import dataclass

from .models import Booking
from .visits import visit_day


@dataclass(frozen=True)
class Return:
    weeks: int
    day: dt.date


def return_day(visit: dt.date, weeks: int) -> dt.date:
    # Counted in days, not hours, so a clock change in between does not move it.
    return visit + dt.timedelta(weeks=weeks)


def suggested_return(booking: Booking) -> Return | None:
    """With several services the shortest interval counts. A visit that did not happen says
    nothing about the next one."""
    if not booking.is_active:
        return None
    weeks = [item.service.return_weeks for item in booking.items.all()]
    known = [value for value in weeks if value is not None]
    if not known:
        return None
    shortest = min(known)
    return Return(shortest, return_day(visit_day(booking), shortest))
