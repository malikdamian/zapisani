import datetime as dt

import pytest
from django.urls import reverse

from core.models import Membership, Perm, Role
from scheduling.models import ClosedDay, TimeOff, TimeOffKind, TimeOffStatus, WorkShift
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

URL = "schedule-calendar"
# Monday to Sunday.
MONDAY = dt.date(2027, 3, 15)
SUNDAY = dt.date(2027, 3, 21)


def shift(person, date, start=9, end=17):
    return WorkShift.objects.create(
        tenant=person.tenant,
        staff_member=person,
        date=date,
        start_time=dt.time(start),
        end_time=dt.time(end),
    )


def day_off(person, first, last=None, status=TimeOffStatus.APPROVED):
    return TimeOff.objects.create(
        tenant=person.tenant,
        staff_member=person,
        first_day=first,
        last_day=last or first,
        kind=TimeOffKind.SICK_LEAVE,
        status=status,
    )


@pytest.fixture
def people(tenant_a):
    return [
        StaffMember.objects.create(tenant=tenant_a, first_name=name) for name in ("Ania", "Ola")
    ]


@pytest.fixture
def staff_client(api_client_for, tenant_a, people):
    """Ania's own account: staff see only their own month schedule, but the whole calendar."""
    client = api_client_for(tenant_a, role=Role.STAFF)
    people[0].membership = Membership.objects.get(user=client.user)
    people[0].save()
    return client


def week(client):
    return client.get(reverse(URL), {"start": MONDAY, "end": SUNDAY})


def test_the_week_has_opening_hours_and_closed_days(staff_client, tenant_a):
    ClosedDay.objects.create(tenant=tenant_a, date=MONDAY + dt.timedelta(days=2), name="Remont")

    days = week(staff_client).json()["days"]

    assert len(days) == 7
    assert days[0] == {
        "date": "2027-03-15",
        "opens_at": "08:00:00",
        "closes_at": "19:00:00",
        "closed_day": None,
    }
    assert days[2] == {
        "date": "2027-03-17",
        "opens_at": None,
        "closes_at": None,
        "closed_day": "Remont",
    }
    assert (days[6]["opens_at"], days[6]["closed_day"]) == (None, None)


def test_staff_see_everyones_shifts_and_absences_but_only_their_own_kind(staff_client, people):
    ania, ola = people
    shift(ania, MONDAY)
    shift(ola, MONDAY, 11, 19)
    day_off(ania, MONDAY + dt.timedelta(days=1))
    day_off(ola, MONDAY + dt.timedelta(days=1), MONDAY + dt.timedelta(days=3))
    day_off(ola, MONDAY + dt.timedelta(days=4), status=TimeOffStatus.REQUESTED)

    body = week(staff_client).json()

    assert body["shifts"] == [
        {
            "staff_member": ania.pk,
            "date": "2027-03-15",
            "start_time": "09:00:00",
            "end_time": "17:00:00",
        },
        {
            "staff_member": ola.pk,
            "date": "2027-03-15",
            "start_time": "11:00:00",
            "end_time": "19:00:00",
        },
    ]
    assert [(row["staff_member"], row["kind"]) for row in body["absences"]] == [
        (ania.pk, "sick_leave"),
        (ola.pk, None),
    ]


def test_planners_see_the_kind_of_every_absence(api_client_for, tenant_a, people):
    planner = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_ALL_SCHEDULES])
    day_off(people[1], MONDAY)

    assert [row["kind"] for row in week(planner).json()["absences"]] == ["sick_leave"]


def test_other_businesses_stay_out(api_client_for, tenant_a, tenant_b):
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Obca")
    shift(stranger, MONDAY)
    day_off(stranger, MONDAY)
    ClosedDay.objects.create(tenant=tenant_b, date=MONDAY, name="Obce")

    body = week(api_client_for(tenant_a)).json()

    assert (body["shifts"], body["absences"], body["days"][0]["closed_day"]) == ([], [], None)


def test_the_range_is_short_and_needs_a_membership(api_client_for, tenant_a):
    owner = api_client_for(tenant_a)

    too_long = owner.get(reverse(URL), {"start": MONDAY, "end": MONDAY + dt.timedelta(days=42)})
    backwards = owner.get(reverse(URL), {"start": SUNDAY, "end": MONDAY})

    assert too_long.status_code == backwards.status_code == 400
    assert week(api_client_for(None)).status_code == 403
