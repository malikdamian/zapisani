import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import Membership, Perm, Role
from scheduling.models import ClosedDay, WorkShift
from scheduling.shifts import is_working, month_pairs, week_pairs
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

SHIFTS = "shift-list"
CHANGES = "shift-changes"
COPY_WEEK = "shift-copy-week"
COPY_MONTH = "shift-copy-month"
WARSAW = ZoneInfo("Europe/Warsaw")

# February 2027 starts on a Monday and has exactly four weeks; Sunday is closed by default.
FEB_1 = dt.date(2027, 2, 1)


def feb(day: int) -> dt.date:
    return dt.date(2027, 2, day)


def t(hour: int, minute: int = 0) -> dt.time:
    return dt.time(hour, minute)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def ola(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ola")


@pytest.fixture
def ewa(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ewa")


def shift(person, date, start, end) -> WorkShift:
    return WorkShift.objects.create(
        tenant=person.tenant, staff_member=person, date=date, start_time=start, end_time=end
    )


def plan(person) -> list[tuple[dt.date, dt.time, dt.time]]:
    return list(
        WorkShift.objects.filter(staff_member=person).values_list("date", "start_time", "end_time")
    )


def cell(person, date, *shifts):
    return {
        "staff_member": person.pk,
        "date": str(date),
        "shifts": [{"start_time": start, "end_time": end} for start, end in shifts],
    }


def changes(client, *cells, month="2027-02"):
    return client.post(reverse(CHANGES), {"month": month, "cells": list(cells)}, format="json")


def own_client(api_client_for, tenant, person, role=Role.STAFF, permissions=None):
    client = api_client_for(tenant, role=role, permissions=permissions)
    person.membership = Membership.objects.get(user=client.user)
    person.save()
    return client


def test_the_owner_and_reception_read_everyones_month(api_client_for, tenant_a, ola):
    shift(ola, dt.date(2027, 1, 29), t(8), t(16))
    february = shift(ola, feb(1), t(8), t(16))

    for role in (Role.OWNER, Role.MANAGER, Role.RECEPTION):
        response = api_client_for(tenant_a, role=role).get(reverse(SHIFTS), {"month": "2027-02"})
        assert response.status_code == 200
        assert response.json() == [
            {
                "id": february.pk,
                "staff_member": ola.pk,
                "date": "2027-02-01",
                "start_time": "08:00:00",
                "end_time": "16:00:00",
            }
        ]


def test_staff_read_only_their_own_shifts(api_client_for, tenant_a, ola, ewa):
    mine = shift(ola, feb(1), t(8), t(16))
    shift(ewa, feb(1), t(12), t(19))
    client = own_client(api_client_for, tenant_a, ola, permissions=[Perm.EDIT_OWN_SCHEDULE])
    nobody = api_client_for(tenant_a, role=Role.STAFF)

    listed = client.get(reverse(SHIFTS), {"month": "2027-02"}).json()
    changed = changes(client, cell(ola, feb(2), ("08:00", "16:00"))).json()

    assert [row["id"] for row in listed] == [mine.pk]
    assert {row["staff_member"] for row in changed} == {ola.pk}
    assert nobody.get(reverse(SHIFTS)).json() == []


def test_view_all_schedules_shows_everyone(api_client_for, tenant_a, ola, ewa):
    shift(ola, feb(1), t(8), t(16))
    shift(ewa, feb(1), t(12), t(19))
    client = own_client(
        api_client_for,
        tenant_a,
        ola,
        permissions=[Perm.EDIT_OWN_SCHEDULE, Perm.VIEW_ALL_SCHEDULES],
    )

    assert len(client.get(reverse(SHIFTS), {"month": "2027-02"}).json()) == 2


def test_the_list_filters_by_person_and_checks_the_month(owner, ola, ewa):
    shift(ola, feb(1), t(8), t(16))
    shift(ewa, feb(1), t(12), t(19))

    response = owner.get(reverse(SHIFTS), {"month": "2027-02", "staff_member": ewa.pk})

    assert [row["staff_member"] for row in response.json()] == [ewa.pk]
    assert owner.get(reverse(SHIFTS), {"month": "2027-13"}).status_code == 400
    assert owner.get(reverse(SHIFTS), {"staff_member": "x"}).status_code == 400


def test_days_are_set_changed_and_cleared_together(owner, ola, ewa):
    kept = shift(ola, feb(2), t(8), t(16))
    cleared = shift(ewa, feb(3), t(8), t(16))

    response = changes(
        owner,
        cell(ola, feb(1), ("08:00", "12:00"), ("14:00", "19:00")),
        cell(ola, feb(2), ("09:00", "17:00")),
        cell(ewa, feb(3)),
        cell(ewa, feb(6), ("09:00", "15:00")),
    )

    assert response.status_code == 200
    assert len(response.json()) == 4
    assert plan(ola) == [
        (feb(1), t(8), t(12)),
        (feb(1), t(14), t(19)),
        (feb(2), t(9), t(17)),
    ]
    assert plan(ewa) == [(feb(6), t(9), t(15))]
    # A changed day keeps its row, so its history shows the change.
    assert WorkShift.objects.get(date=feb(2)).pk == kept.pk
    assert kept.history.count() == 2
    assert not WorkShift.objects.filter(pk=cleared.pk).exists()
    assert cleared.history.first().history_type == "-"


@pytest.mark.parametrize(
    ("date", "shifts", "message"),
    [
        (feb(1), [("07:00", "12:00")], "W tym dniu salon jest otwarty od 08:00 do 19:00."),
        (feb(6), [("09:00", "16:00")], "W tym dniu salon jest otwarty od 09:00 do 15:00."),
        (feb(7), [("10:00", "12:00")], "W tym dniu salon jest zamknięty."),
        (feb(1), [("12:00", "10:00")], "Zmiana musi kończyć się później, niż się zaczyna."),
        (
            feb(1),
            [("08:00", "13:00"), ("12:00", "16:00")],
            "Zmiany jednej osoby nie mogą na siebie nachodzić.",
        ),
    ],
)
def test_shifts_must_fit_the_opening_hours_and_not_overlap(owner, ola, date, shifts, message):
    response = changes(owner, cell(ola, feb(2), ("08:00", "16:00")), cell(ola, date, *shifts))

    assert response.status_code == 400
    assert response.json() == {"cells": {"1": {"shifts": [message]}}}
    assert plan(ola) == []


def test_a_closed_day_cannot_have_shifts(owner, tenant_a, ola):
    ClosedDay.objects.create(tenant=tenant_a, date=feb(1))

    response = changes(owner, cell(ola, feb(1), ("08:00", "16:00")))

    assert response.json() == {"cells": {"0": {"shifts": ["W tym dniu salon jest zamknięty."]}}}


def test_back_to_back_shifts_are_allowed(owner, ola):
    response = changes(owner, cell(ola, feb(1), ("08:00", "12:00"), ("12:00", "19:00")))

    assert response.status_code == 200


@pytest.mark.parametrize(
    ("cells", "error"),
    [
        (
            [("ola", dt.date(2027, 3, 1), ("08:00", "16:00"))],
            {"cells": {"0": {"date": ["Ten dzień nie należy do tego miesiąca."]}}},
        ),
        (
            [("ola", FEB_1, ("08:00", "16:00")), ("ola", FEB_1, ("09:00", "17:00"))],
            {"cells": {"1": {"date": ["Ten dzień tej osoby został wysłany dwa razy."]}}},
        ),
        (
            [
                (
                    "ola",
                    FEB_1,
                    ("08:00", "09:00"),
                    ("10:00", "11:00"),
                    ("12:00", "13:00"),
                    ("14:00", "15:00"),
                )
            ],
            {"cells": {"0": {"shifts": ["Jedna osoba może mieć najwyżej 3 zmiany dziennie."]}}},
        ),
    ],
)
def test_the_changes_are_checked(owner, ola, cells, error):
    response = changes(owner, *(cell(ola, date, *shifts) for _, date, *shifts in cells))

    assert response.status_code == 400
    assert response.json() == error


def test_an_inactive_person_gets_no_shifts_but_can_be_cleared(owner, ola):
    shift(ola, feb(1), t(8), t(16))
    ola.is_active = False
    ola.save()

    assert changes(owner, cell(ola, feb(2), ("08:00", "16:00"))).json() == {
        "cells": {"0": {"shifts": ["Ta osoba jest już nieaktywna."]}}
    }
    assert changes(owner, cell(ola, feb(1))).status_code == 200
    assert plan(ola) == []


def test_the_month_must_be_valid(owner, ola):
    response = changes(owner, cell(ola, feb(1)), month="2027-2")

    assert response.status_code == 400
    assert "month" in response.json()


def test_staff_change_only_their_own_row(api_client_for, tenant_a, ola, ewa):
    client = own_client(api_client_for, tenant_a, ola, permissions=[Perm.EDIT_OWN_SCHEDULE])

    assert changes(client, cell(ola, feb(1), ("08:00", "16:00"))).status_code == 200
    response = changes(client, cell(ewa, feb(1), ("08:00", "16:00")))
    assert response.status_code == 403
    assert plan(ewa) == []


def test_without_a_schedule_flag_nothing_changes(api_client_for, tenant_a, ola):
    client = own_client(api_client_for, tenant_a, ola, permissions=[])

    assert changes(client, cell(ola, feb(1), ("08:00", "16:00"))).status_code == 403
    response = client.post(reverse(COPY_MONTH), {"month": "2027-03"}, format="json")
    assert response.json() == {"copied": 0, "skipped": 0}


def test_an_account_without_a_person_cannot_change_rows(api_client_for, tenant_a, ola):
    client = api_client_for(tenant_a, role=Role.RECEPTION)

    assert changes(client, cell(ola, feb(1), ("08:00", "16:00"))).status_code == 403


def test_edit_all_schedules_changes_everyone(api_client_for, tenant_a, ola, ewa):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_ALL_SCHEDULES])

    response = changes(
        client, cell(ola, feb(1), ("08:00", "16:00")), cell(ewa, feb(1), ("12:00", "19:00"))
    )

    assert response.status_code == 200


def test_other_business_people_are_not_found(owner, tenant_b):
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Obca")

    response = changes(owner, cell(stranger, feb(1), ("08:00", "16:00")))
    copy = owner.post(
        reverse(COPY_MONTH), {"month": "2027-03", "staff_member": stranger.pk}, format="json"
    )

    assert response.status_code == 400
    assert copy.status_code == 400
    assert plan(stranger) == []


def test_week_pairs_cover_the_rest_of_the_month():
    pairs = week_pairs(FEB_1, FEB_1, feb(28))

    assert len(pairs) == 21
    assert [target for source, target in pairs if source == FEB_1] == [feb(8), feb(15), feb(22)]


def test_month_pairs_match_weekdays():
    pairs = dict(
        (target, source)
        for source, target in month_pairs(dt.date(2027, 3, 1), dt.date(2027, 3, 31))
    )

    assert pairs[dt.date(2027, 3, 1)] == FEB_1
    assert pairs[dt.date(2027, 3, 28)] == feb(28)
    # The 29th to 31st have no week in February; they take the week before.
    assert pairs[dt.date(2027, 3, 29)] == feb(22)
    assert pairs[dt.date(2027, 3, 31)] == feb(24)
    # January 2027 starts on a Friday: it takes the first Friday of December 2026.
    january = dict(
        (target, source)
        for source, target in month_pairs(dt.date(2027, 1, 1), dt.date(2027, 1, 31))
    )
    assert january[dt.date(2027, 1, 1)] == dt.date(2026, 12, 4)


def test_copy_week_fills_the_month_without_overwriting(owner, tenant_a, ola, ewa):
    shift(ola, feb(1), t(8), t(16))
    shift(ola, feb(6), t(9), t(15))
    shift(ola, feb(15), t(12), t(19))
    shift(ewa, feb(2), t(10), t(18))
    ClosedDay.objects.create(tenant=tenant_a, date=feb(22))

    response = owner.post(
        reverse(COPY_WEEK),
        {"month": "2027-02", "week_start": "2027-02-01", "staff_member": ola.pk},
        format="json",
    )

    assert response.json() == {"copied": 4, "skipped": 2}
    assert [date.day for date, *_ in plan(ola)] == [1, 6, 8, 13, 15, 20, 27]
    assert (feb(15), t(12), t(19)) in plan(ola)
    assert plan(ewa) == [(feb(2), t(10), t(18))]


def test_copy_week_for_everyone_and_checks(owner, ola, ewa):
    shift(ola, feb(1), t(8), t(16))
    shift(ewa, feb(2), t(10), t(18))
    url = reverse(COPY_WEEK)

    response = owner.post(url, {"month": "2027-02", "week_start": "2027-02-01"}, format="json")

    assert response.json() == {"copied": 6, "skipped": 0}
    not_monday = owner.post(url, {"month": "2027-02", "week_start": "2027-02-02"}, format="json")
    assert not_monday.json() == {"week_start": ["Wybierz poniedziałek."]}
    other_month = owner.post(url, {"month": "2027-02", "week_start": "2027-03-08"}, format="json")
    assert other_month.json() == {"week_start": ["Ten tydzień nie należy do tego miesiąca."]}


def test_copy_previous_month(owner, ola):
    shift(ola, feb(1), t(8), t(16))
    shift(ola, feb(22), t(12), t(19))
    shift(ola, dt.date(2027, 3, 8), t(9), t(10))

    response = owner.post(reverse(COPY_MONTH), {"month": "2027-03"}, format="json")

    assert response.json() == {"copied": 3, "skipped": 0}
    march = [(date, start) for date, start, _ in plan(ola) if date.month == 3]
    assert march == [
        (dt.date(2027, 3, 1), t(8)),
        (dt.date(2027, 3, 8), t(9)),
        (dt.date(2027, 3, 22), t(12)),
        (dt.date(2027, 3, 29), t(12)),
    ]


def test_staff_copy_only_their_own_row(api_client_for, tenant_a, ola, ewa):
    client = own_client(api_client_for, tenant_a, ola, permissions=[Perm.EDIT_OWN_SCHEDULE])
    shift(ola, feb(1), t(8), t(16))
    shift(ewa, feb(1), t(8), t(16))

    response = client.post(reverse(COPY_MONTH), {"month": "2027-03"}, format="json")
    other = client.post(
        reverse(COPY_MONTH), {"month": "2027-03", "staff_member": ewa.pk}, format="json"
    )

    assert response.json() == {"copied": 1, "skipped": 0}
    assert other.status_code == 403
    assert len(plan(ewa)) == 1


def at(date: dt.date, time: dt.time) -> dt.datetime:
    return dt.datetime.combine(date, time, tzinfo=WARSAW).astimezone(dt.UTC)


def test_is_working(tenant_a, ola, ewa):
    shift(ola, feb(1), t(8), t(12))
    shift(ola, feb(1), t(12), t(16))
    shift(ola, feb(2), t(8), t(11))
    shift(ola, feb(2), t(13), t(19))

    assert is_working(ola, at(feb(1), t(9)), at(feb(1), t(10)))
    assert is_working(ola, at(feb(1), t(11)), at(feb(1), t(13)))
    assert is_working(ola, at(feb(1), t(8)), at(feb(1), t(16)))
    assert not is_working(ola, at(feb(1), t(15)), at(feb(1), t(17)))
    assert not is_working(ola, at(feb(2), t(10)), at(feb(2), t(14)))
    assert not is_working(ola, at(feb(3), t(10)), at(feb(3), t(11)))
    assert not is_working(ewa, at(feb(1), t(9)), at(feb(1), t(10)))
    ClosedDay.objects.create(tenant=tenant_a, date=feb(1))
    assert not is_working(ola, at(feb(1), t(9)), at(feb(1), t(10)))


def test_deactivating_a_person_removes_her_future_shifts(owner, ola):
    today = timezone.localdate(timezone=WARSAW)
    for offset in (-1, 0, 1, 30):
        shift(ola, today + dt.timedelta(days=offset), t(8), t(16))
    url = reverse("staffmember-detail", kwargs={"pk": ola.pk})

    owner.patch(url, {"is_active": False}, format="json")

    assert [date for date, *_ in plan(ola)] == [today - dt.timedelta(days=1), today]
    owner.patch(url, {"is_active": True}, format="json")
    assert len(plan(ola)) == 2
