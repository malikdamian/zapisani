"""The month view of the calendar (CAL-12, DECISIONS.md "Main calendar view")."""

import datetime as dt

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from core.models import Membership, Perm, Role
from scheduling.models import (
    BlockKind,
    CalendarBlock,
    ClosedDay,
    TimeOff,
    TimeOffKind,
    TimeOffStatus,
)

from .conftest import MONDAY, at

pytestmark = pytest.mark.django_db

URL = "booking-month"
TUESDAY = MONDAY + dt.timedelta(days=1)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def month(api, start=MONDAY, end=TUESDAY):
    return api.get(reverse(URL), {"start": start, "end": end})


def book(api, salon, person, start, accept=False):
    body = {
        "client": salon.zofia.pk,
        "items": [{"service": salon.manicure.pk, "staff_member": person.pk, "starts_at": start}],
        "accept_warnings": accept,
    }
    response = api.post(reverse("booking-list"), body, format="json")
    assert response.status_code == 201, response.json()
    return response.json()


def people(body, date=MONDAY):
    day = next(day for day in body if day["date"] == date.isoformat())
    return {person["staff_member"]: person for person in day["people"]}


def block(salon, start, end, people=(), whole_team=False, title="Zebranie zespołu"):
    kind = BlockKind.objects.create(tenant=salon.tenant, name=title, color="#868E96")
    item = CalendarBlock.objects.create(
        tenant=salon.tenant,
        kind=kind,
        title=title,
        starts_at=start,
        ends_at=end,
        whole_team=whole_team,
    )
    item.staff_members.set(people)
    return item


def away(salon, person, kind=TimeOffKind.SICK_LEAVE):
    TimeOff.objects.create(
        tenant=salon.tenant,
        staff_member=person,
        first_day=MONDAY,
        last_day=MONDAY,
        kind=kind,
        status=TimeOffStatus.APPROVED,
    )


def test_each_day_counts_the_visits_and_the_free_time_of_her_shift(owner, salon):
    book(owner, salon, salon.ania, at(10).isoformat())
    book(owner, salon, salon.ania, at(12).isoformat())
    cancelled = book(owner, salon, salon.ola, at(10).isoformat())
    owner.post(
        reverse("booking-set-status", kwargs={"pk": cancelled["id"]}),
        {"version": cancelled["version"], "status": "cancelled_client", "cancel_reason": "client"},
        format="json",
    )

    body = month(owner).json()
    monday = people(body)

    assert [day["date"] for day in body] == [MONDAY.isoformat(), TUESDAY.isoformat()]
    assert monday[salon.ania.pk] == {
        "staff_member": salon.ania.pk,
        "hours": [{"start": "09:00:00", "end": "17:00:00"}],
        "absent": False,
        "absence_kind": None,
        "visits": 2,
        "free_minutes": 6 * 60,
    }
    assert (monday[salon.ola.pk]["visits"], monday[salon.ola.pk]["free_minutes"]) == (0, 8 * 60)
    assert people(body, TUESDAY) == {}


def test_a_visit_on_a_day_without_a_shift_still_counts(owner, salon):
    book(owner, salon, salon.ania, at(10, date=TUESDAY).isoformat(), accept=True)

    tuesday = people(month(owner).json(), TUESDAY)

    assert tuesday[salon.ania.pk]["hours"] == []
    assert (tuesday[salon.ania.pk]["visits"], tuesday[salon.ania.pk]["free_minutes"]) == (1, 0)


def test_blocks_take_free_time_and_team_blocks_show_on_the_day(owner, salon):
    book(owner, salon, salon.ania, at(9, 30).isoformat(), accept=True)
    block(salon, at(9), at(10), whole_team=True)
    block(salon, at(13), at(14), people=[salon.ola], title="Lekarz")

    body = month(owner).json()
    monday = people(body)

    # The visit 9:30-10:30 and the meeting 9:00-10:00 take 90 minutes together, not 120.
    assert monday[salon.ania.pk]["free_minutes"] == 8 * 60 - 90
    assert monday[salon.ola.pk]["free_minutes"] == 8 * 60 - 60 - 60
    assert [item["title"] for item in body[0]["blocks"]] == ["Zebranie zespołu"]
    assert body[0]["blocks"][0]["color"] == "#868E96"
    assert body[1]["blocks"] == []


def test_time_off_shows_without_hours_and_its_kind_only_to_who_may_see_it(
    owner, salon, api_client_for, tenant_a
):
    away(salon, salon.ania)
    colleague = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_ALL_BOOKINGS])
    nobody = api_client_for(tenant_a, role=Role.STAFF)
    herself = api_client_for(tenant_a, role=Role.STAFF)
    salon.ania.membership = Membership.objects.get(user=herself.user, tenant=tenant_a)
    salon.ania.save()

    for_owner = people(month(owner).json())[salon.ania.pk]
    for_colleague = people(month(colleague).json())[salon.ania.pk]
    for_herself = people(month(herself).json())[salon.ania.pk]

    assert (for_owner["absent"], for_owner["hours"], for_owner["free_minutes"]) == (True, [], 0)
    assert for_owner["absence_kind"] == for_herself["absence_kind"] == "sick_leave"
    assert for_colleague["absent"] is True
    assert for_colleague["absence_kind"] is None
    assert people(month(nobody).json()) == {}


def test_a_closed_day_has_its_name_and_no_opening_hours(owner, salon):
    ClosedDay.objects.create(tenant=salon.tenant, date=TUESDAY, name="Wielkanoc")

    tuesday = month(owner).json()[1]

    assert (tuesday["closed_day"], tuesday["opens_at"], tuesday["closes_at"]) == (
        "Wielkanoc",
        None,
        None,
    )


def test_the_range_is_at_most_six_weeks_and_needs_both_days(owner):
    six_weeks = month(owner, MONDAY, MONDAY + dt.timedelta(days=41))
    too_long = month(owner, MONDAY, MONDAY + dt.timedelta(days=42))
    only_changes = owner.get(reverse(URL), {"changed_since": at(9).isoformat()})

    assert six_weeks.status_code == 200
    assert len(six_weeks.json()) == 42
    assert too_long.status_code == only_changes.status_code == 400


def test_every_member_sees_the_month_and_nobody_else(api_client_for, tenant_a):
    staff = api_client_for(tenant_a, role=Role.STAFF, permissions=[])

    assert month(staff).status_code == 200
    assert month(api_client_for(None)).status_code == 403
    assert month(APIClient()).status_code in (401, 403)


def test_another_salon_sees_nothing_of_this_one(owner, salon, api_client_for, tenant_b):
    book(owner, salon, salon.ania, at(10).isoformat())
    block(salon, at(9), at(10), whole_team=True)
    away(salon, salon.ola)

    body = month(api_client_for(tenant_b)).json()

    assert [(day["people"], day["blocks"]) for day in body] == [([], []), ([], [])]
