"""Time off: whole days a person is away (SVC-7, docs/DECISIONS.md).

Only approved time off counts as away. It never changes the shifts, so cancelling it brings
the plan back.
"""

import datetime as dt
from collections.abc import Iterable

from django.conf import settings
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.formats import date_format

from core.emails import send_template
from core.models import Membership, Perm, Tenant, User
from staff.models import StaffMember

from .models import TimeOff, TimeOffStatus
from .opening import schedule_settings

DAY = dt.timedelta(days=1)
ACTIVE = (TimeOffStatus.REQUESTED, TimeOffStatus.APPROVED)


def between(tenant: Tenant, first: dt.date, last: dt.date) -> QuerySet[TimeOff]:
    """Time off of any status that has at least one day from ``first`` to ``last``."""
    return TimeOff.objects.for_tenant(tenant).filter(first_day__lte=last, last_day__gte=first)


def days_off(tenant: Tenant, first: dt.date, last: dt.date) -> set[tuple[int, dt.date]]:
    """(person id, date) of every approved day off from ``first`` to ``last``."""
    days = set()
    for row in between(tenant, first, last).filter(status=TimeOffStatus.APPROVED):
        day = max(row.first_day, first)
        while day <= min(row.last_day, last):
            days.add((row.staff_member_id, day))
            day += DAY
    return days


def is_off(member: StaffMember, date: dt.date) -> bool:
    return (member.pk, date) in days_off(member.tenant, date, date)


def overlaps(member: StaffMember, first: dt.date, last: dt.date) -> bool:
    """Whether the person already has waiting or approved time off on one of these days."""
    rows = between(member.tenant, first, last).filter(staff_member=member, status__in=ACTIVE)
    return rows.exists()


def request_time_off(membership: Membership, time_off: TimeOff) -> TimeOff:
    """Saves new time off: approved at once when approval is off or the author plans everyone,
    waiting otherwise. People who plan everyone's schedule get an e-mail."""
    tenant, user = membership.tenant, membership.user
    time_off.tenant, time_off.requested_by = tenant, user
    approval = schedule_settings(tenant).time_off_requires_approval
    if approval and not membership.has_perm(Perm.EDIT_ALL_SCHEDULES):
        time_off.status = TimeOffStatus.REQUESTED
    else:
        time_off.status = TimeOffStatus.APPROVED
        time_off.decided_by, time_off.decided_at = user, timezone.now()
    time_off.save()
    for recipient in planners(tenant, exclude=user):
        _notify(recipient, time_off, author=user)
    return time_off


def decide(time_off: TimeOff, user: User, status: TimeOffStatus) -> TimeOff:
    time_off.status = status
    time_off.decided_by, time_off.decided_at = user, timezone.now()
    time_off.save()
    return time_off


def planners(tenant: Tenant, exclude: User | None = None) -> Iterable[User]:
    """Active users who plan everyone's schedule, so they decide on time off."""
    memberships = Membership.objects.for_tenant(tenant).filter(is_active=True, user__is_active=True)
    for membership in memberships.select_related("user"):
        if membership.has_perm(Perm.EDIT_ALL_SCHEDULES) and membership.user != exclude:
            yield membership.user


def days_label(first: dt.date, last: dt.date) -> str:
    """ "3 lutego 2027", or both days joined by a dash when there are several."""
    days = [date_format(day, "j E Y") for day in (first, last)]
    return days[0] if first == last else " – ".join(days)  # noqa: RUF001


def _notify(recipient: User, time_off: TimeOff, author: User) -> None:
    send_template(
        "time_off",
        recipient.email,
        {
            "user": recipient,
            "approved": time_off.status == TimeOffStatus.APPROVED,
            "person": str(time_off.staff_member),
            "kind": time_off.get_kind_display(),
            "days": days_label(time_off.first_day, time_off.last_day),
            "note": time_off.note,
            "author_name": author.get_full_name() or author.email,
            "link": f"{settings.FRONTEND_URL}/staff/time-off",
        },
    )
