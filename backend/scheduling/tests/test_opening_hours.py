import datetime as dt

import pytest
from django.urls import reverse

from core.models import Role
from scheduling.models import ClosedDay, OpeningHours, ScheduleSettings, Weekday
from scheduling.opening import (
    add_closed_days,
    easter,
    is_open,
    opening_hours,
    polish_holidays,
    schedule_settings,
)

pytestmark = pytest.mark.django_db

HOURS = "opening-hours-list"
CLOSED_DAYS = "closed-day-list"
HOLIDAYS = "closed-day-holidays"
SETTINGS = "schedule-settings"

# 2027-03-01 is a Monday.
MONDAY = dt.date(2027, 3, 1)
SATURDAY = dt.date(2027, 3, 6)
SUNDAY = dt.date(2027, 3, 7)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def day(tenant, weekday) -> OpeningHours:
    return OpeningHours.objects.get(tenant=tenant, weekday=weekday)


def t(hour: int, minute: int = 0) -> dt.time:
    return dt.time(hour, minute)


def test_a_new_business_gets_the_default_hours(owner, tenant_a):
    response = owner.get(reverse(HOURS))

    assert response.status_code == 200
    assert [
        (row["weekday"], row["opens_at"], row["closes_at"], row["is_closed"])
        for row in response.json()
    ] == [
        (0, "08:00:00", "19:00:00", False),
        (1, "08:00:00", "19:00:00", False),
        (2, "08:00:00", "19:00:00", False),
        (3, "08:00:00", "19:00:00", False),
        (4, "08:00:00", "19:00:00", False),
        (5, "09:00:00", "15:00:00", False),
        (6, "09:00:00", "15:00:00", True),
    ]
    assert OpeningHours.objects.for_tenant(tenant_a).count() == 7
    # A second read creates nothing new.
    owner.get(reverse(HOURS))
    assert OpeningHours.objects.for_tenant(tenant_a).count() == 7


def test_the_hours_of_a_day_change_with_history(owner, tenant_a):
    opening_hours(tenant_a)
    saturday = day(tenant_a, Weekday.SATURDAY)
    url = reverse("opening-hours-detail", kwargs={"pk": saturday.pk})

    response = owner.patch(url, {"opens_at": "10:00", "closes_at": "16:30"}, format="json")

    assert response.status_code == 200
    saturday.refresh_from_db()
    assert (saturday.opens_at, saturday.closes_at) == (t(10), t(16, 30))
    history = owner.get(reverse("opening-hours-history", kwargs={"pk": saturday.pk})).json()
    assert {change["field"] for change in history[0]["changes"]} == {"opens_at", "closes_at"}


def test_a_closed_day_keeps_its_hours(owner, tenant_a):
    opening_hours(tenant_a)
    monday = day(tenant_a, Weekday.MONDAY)
    url = reverse("opening-hours-detail", kwargs={"pk": monday.pk})

    owner.patch(url, {"is_closed": True}, format="json")
    response = owner.patch(url, {"is_closed": False}, format="json")

    assert response.json()["opens_at"] == "08:00:00"
    assert response.json()["is_closed"] is False


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({"opens_at": "19:00", "closes_at": "08:00"}, "closes_at"),
        ({"opens_at": "10:00", "closes_at": "10:00"}, "closes_at"),
        ({"closes_at": "07:00"}, "closes_at"),
        ({"opens_at": None}, "opens_at"),
    ],
)
def test_an_open_day_needs_valid_hours(owner, tenant_a, data, field):
    opening_hours(tenant_a)
    url = reverse("opening-hours-detail", kwargs={"pk": day(tenant_a, Weekday.MONDAY).pk})

    response = owner.patch(url, data, format="json")

    assert response.status_code == 400
    assert field in response.json()


def test_the_weekday_cannot_be_changed(owner, tenant_a):
    opening_hours(tenant_a)
    monday = day(tenant_a, Weekday.MONDAY)
    url = reverse("opening-hours-detail", kwargs={"pk": monday.pk})

    owner.patch(url, {"weekday": Weekday.SUNDAY}, format="json")

    monday.refresh_from_db()
    assert monday.weekday == Weekday.MONDAY


def test_closed_days_are_added_and_archived(owner, tenant_a):
    response = owner.post(
        reverse(CLOSED_DAYS), {"date": "2027-02-15", "name": "Inwentaryzacja"}, format="json"
    )
    assert response.status_code == 201
    url = reverse("closed-day-detail", kwargs={"pk": response.json()["id"]})

    response = owner.patch(url, {"is_archived": True}, format="json")

    assert response.json()["is_archived"] is True
    assert ClosedDay.objects.get().is_archived


def test_a_date_is_closed_once(owner, tenant_a):
    ClosedDay.objects.create(tenant=tenant_a, date=dt.date(2027, 2, 15))
    data = {"date": "2027-02-15"}

    response = owner.post(reverse(CLOSED_DAYS), data, format="json")

    assert response.status_code == 400
    assert response.json() == {"date": ["Ten dzień jest już na liście dni zamkniętych."]}


def test_an_archived_date_can_be_closed_again(owner, tenant_a):
    old = ClosedDay.objects.create(tenant=tenant_a, date=dt.date(2027, 2, 15), is_archived=True)
    assert (
        owner.post(reverse(CLOSED_DAYS), {"date": "2027-02-15"}, format="json").status_code == 201
    )

    url = reverse("closed-day-detail", kwargs={"pk": old.pk})
    response = owner.patch(url, {"is_archived": False}, format="json")

    assert response.status_code == 400


def test_the_closed_days_list_is_by_date(owner, tenant_a):
    for date in (dt.date(2027, 5, 1), dt.date(2027, 1, 1)):
        ClosedDay.objects.create(tenant=tenant_a, date=date)

    response = owner.get(reverse(CLOSED_DAYS))

    assert [row["date"] for row in response.json()] == ["2027-01-01", "2027-05-01"]


def test_easter_dates():
    assert [easter(year) for year in (2024, 2025, 2026, 2027, 2028)] == [
        dt.date(2024, 3, 31),
        dt.date(2025, 4, 20),
        dt.date(2026, 4, 5),
        dt.date(2027, 3, 28),
        dt.date(2028, 4, 16),
    ]


def test_polish_holidays_of_2027():
    assert polish_holidays(2027) == [
        (dt.date(2027, 1, 1), "Nowy Rok"),
        (dt.date(2027, 1, 6), "Trzech Króli"),
        (dt.date(2027, 3, 28), "Wielkanoc"),
        (dt.date(2027, 3, 29), "Poniedziałek Wielkanocny"),
        (dt.date(2027, 5, 1), "Święto Pracy"),
        (dt.date(2027, 5, 3), "Święto Konstytucji 3 Maja"),
        (dt.date(2027, 5, 16), "Zielone Świątki"),
        (dt.date(2027, 5, 27), "Boże Ciało"),
        (dt.date(2027, 8, 15), "Wniebowzięcie NMP"),
        (dt.date(2027, 11, 1), "Wszystkich Świętych"),
        (dt.date(2027, 11, 11), "Święto Niepodległości"),
        (dt.date(2027, 12, 24), "Wigilia"),
        (dt.date(2027, 12, 25), "Boże Narodzenie (pierwszy dzień)"),
        (dt.date(2027, 12, 26), "Boże Narodzenie (drugi dzień)"),
    ]


def test_christmas_eve_is_a_holiday_from_2025():
    assert dt.date(2024, 12, 24) not in dict(polish_holidays(2024))
    assert dt.date(2025, 12, 24) in dict(polish_holidays(2025))


def test_holidays_are_added_once_and_archived_ones_stay_open(owner, tenant_a):
    ClosedDay.objects.create(tenant=tenant_a, date=dt.date(2027, 1, 1), name="Sylwester")
    ClosedDay.objects.create(tenant=tenant_a, date=dt.date(2027, 1, 6), is_archived=True)

    response = owner.post(reverse(HOLIDAYS), {"year": 2027}, format="json")

    assert response.status_code == 201
    assert len(response.json()) == 12
    assert ClosedDay.objects.get(date=dt.date(2027, 1, 1)).name == "Sylwester"
    assert not ClosedDay.objects.filter(date=dt.date(2027, 1, 6), is_archived=False).exists()
    again = owner.post(reverse(HOLIDAYS), {"year": 2027}, format="json")
    assert again.json() == []


def test_holidays_need_a_sensible_year(owner):
    response = owner.post(reverse(HOLIDAYS), {"year": 1999}, format="json")

    assert response.status_code == 400


def test_is_open(tenant_a):
    assert is_open(tenant_a, MONDAY, t(8), t(19))
    assert is_open(tenant_a, MONDAY, t(10), t(11, 30))
    assert not is_open(tenant_a, MONDAY, t(7, 30), t(9))
    assert not is_open(tenant_a, MONDAY, t(18), t(19, 15))
    assert not is_open(tenant_a, MONDAY, t(12), t(12))
    assert is_open(tenant_a, SATURDAY, t(9), t(15))
    assert not is_open(tenant_a, SATURDAY, t(14), t(16))
    assert not is_open(tenant_a, SUNDAY, t(10), t(11))


def test_is_open_follows_changes_and_closed_days(tenant_a):
    opening_hours(tenant_a)
    sunday = day(tenant_a, Weekday.SUNDAY)
    sunday.is_closed = False
    sunday.save()
    ClosedDay.objects.create(tenant=tenant_a, date=MONDAY)
    ClosedDay.objects.create(tenant=tenant_a, date=SATURDAY, is_archived=True)

    assert is_open(tenant_a, SUNDAY, t(10), t(11))
    assert not is_open(tenant_a, MONDAY, t(10), t(11))
    assert is_open(tenant_a, SATURDAY, t(10), t(11))


def test_settings_require_approval_by_default_and_change(owner, tenant_a):
    assert owner.get(reverse(SETTINGS)).json() == {"time_off_requires_approval": True}

    response = owner.patch(reverse(SETTINGS), {"time_off_requires_approval": False}, format="json")

    assert response.json() == {"time_off_requires_approval": False}
    assert schedule_settings(tenant_a).time_off_requires_approval is False
    assert ScheduleSettings.objects.count() == 1


@pytest.mark.parametrize("role, reads", [(Role.RECEPTION, 200), (Role.STAFF, 403)])
def test_reading_needs_a_flag_and_changes_need_manage_settings(
    api_client_for, tenant_a, role, reads
):
    client = api_client_for(tenant_a, role=role)
    opening_hours(tenant_a)
    monday = day(tenant_a, Weekday.MONDAY)
    closed = ClosedDay.objects.create(tenant=tenant_a, date=MONDAY)

    assert client.get(reverse(HOURS)).status_code == reads
    assert client.get(reverse(CLOSED_DAYS)).status_code == reads
    assert client.get(reverse(SETTINGS)).status_code == reads
    changes = [
        client.patch(
            reverse("opening-hours-detail", kwargs={"pk": monday.pk}),
            {"is_closed": True},
            format="json",
        ),
        client.post(reverse(CLOSED_DAYS), {"date": "2027-03-02"}, format="json"),
        client.patch(
            reverse("closed-day-detail", kwargs={"pk": closed.pk}),
            {"is_archived": True},
            format="json",
        ),
        client.post(reverse(HOLIDAYS), {"year": 2027}, format="json"),
        client.patch(reverse(SETTINGS), {"time_off_requires_approval": False}, format="json"),
    ]
    assert [response.status_code for response in changes] == [403] * 5


def test_a_manager_changes_settings(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.MANAGER)

    response = client.patch(reverse(SETTINGS), {"time_off_requires_approval": False}, format="json")

    assert response.status_code == 200


def test_each_business_has_its_own_hours_days_and_settings(owner, tenant_a, tenant_b):
    opening_hours(tenant_b)
    other_monday = day(tenant_b, Weekday.MONDAY)
    schedule_settings(tenant_b)
    add_closed_days(tenant_b, [(MONDAY, "B")])

    owner.patch(reverse(SETTINGS), {"time_off_requires_approval": False}, format="json")
    hours = owner.get(reverse(HOURS)).json()
    url = reverse("opening-hours-detail", kwargs={"pk": other_monday.pk})

    assert other_monday.pk not in [row["id"] for row in hours]
    assert owner.patch(url, {"is_closed": True}, format="json").status_code == 404
    assert owner.get(reverse(CLOSED_DAYS)).json() == []
    assert owner.post(reverse(CLOSED_DAYS), {"date": str(MONDAY)}, format="json").status_code == 201
    assert schedule_settings(tenant_b).time_off_requires_approval is True
    assert is_open(tenant_a, MONDAY, t(10), t(11)) is False
    assert is_open(tenant_b, dt.date(2027, 3, 2), t(10), t(11)) is True


def test_the_migration_gives_every_business_the_default_hours(tenant_a):
    from importlib import import_module

    from django.apps import apps

    migration = import_module("scheduling.migrations.0002_default_hours")
    migration.default_hours(apps, None)
    migration.default_hours(apps, None)

    assert OpeningHours.objects.for_tenant(tenant_a).count() == 7
    assert day(tenant_a, Weekday.SUNDAY).is_closed
    assert ScheduleSettings.objects.for_tenant(tenant_a).count() == 1
