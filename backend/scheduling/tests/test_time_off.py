import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import Membership, Perm, Role
from scheduling.models import ScheduleSettings, TimeOff, TimeOffKind, TimeOffStatus, WorkShift
from scheduling.shifts import is_working
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

LIST = "time-off-list"
WARSAW = ZoneInfo("Europe/Warsaw")


def feb(day: int) -> dt.date:
    return dt.date(2027, 2, day)


def at(date: dt.date, hour: int) -> dt.datetime:
    return dt.datetime.combine(date, dt.time(hour), tzinfo=WARSAW)


def detail(name: str, time_off: TimeOff) -> str:
    return reverse(f"time-off-{name}", args=[time_off.pk])


@pytest.fixture
def ola(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ola", last_name="Nowak")


@pytest.fixture
def ewa(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ewa")


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def own_client(api_client_for, tenant, person, role=Role.STAFF, permissions=None):
    if permissions is None and role == Role.STAFF:
        permissions = [Perm.EDIT_OWN_SCHEDULE]
    client = api_client_for(tenant, role=role, permissions=permissions)
    person.membership = Membership.objects.get(user=client.user)
    person.save()
    return client


def time_off(person, first, last=None, status=TimeOffStatus.APPROVED, note="") -> TimeOff:
    return TimeOff.objects.create(
        tenant=person.tenant,
        staff_member=person,
        first_day=first,
        last_day=last or first,
        kind=TimeOffKind.VACATION,
        status=status,
        note=note,
    )


def request(client, person, first, last=None, **extra):
    data = {
        "staff_member": person.pk,
        "first_day": str(first),
        "last_day": str(last or first),
        "kind": "vacation",
        **extra,
    }
    return client.post(reverse(LIST), data, format="json")


def test_a_request_waits_and_the_planners_get_an_email(
    api_client_for, tenant_a, ola, owner, mailoutbox
):
    manager = api_client_for(tenant_a, role=Role.MANAGER)
    api_client_for(tenant_a, role=Role.RECEPTION)
    client = own_client(api_client_for, tenant_a, ola)

    response = request(client, ola, feb(3), feb(5), note="Wesele siostry")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "requested"
    assert body["decided_by"] is None
    assert body["requested_by"]["email"] == client.user.email
    assert sorted(mail.to[0] for mail in mailoutbox) == sorted(
        [owner.user.email, manager.user.email]
    )
    mail = mailoutbox[0]
    assert mail.subject == "Zapisani: wniosek o wolne – Ola Nowak"  # noqa: RUF001
    assert "czeka na zatwierdzenie" in mail.body
    assert "Termin: 3 lutego 2027 – 5 lutego 2027" in mail.body  # noqa: RUF001
    assert "Uwagi: Wesele siostry" in mail.body
    assert "http://app.test/staff/time-off" in mail.body


def test_without_approval_a_request_is_approved_at_once(api_client_for, tenant_a, ola, owner):
    ScheduleSettings.objects.create(tenant=tenant_a, time_off_requires_approval=False)
    client = own_client(api_client_for, tenant_a, ola)

    body = request(client, ola, feb(3)).json()

    assert body["status"] == "approved"
    assert body["decided_by"]["email"] == client.user.email
    assert body["decided_at"] is not None


def test_a_planner_adds_approved_time_off_and_others_are_told(
    api_client_for, tenant_a, ola, owner, mailoutbox
):
    manager = api_client_for(tenant_a, role=Role.MANAGER)

    response = request(owner, ola, feb(3), kind="sick_leave")

    assert response.json()["status"] == "approved"
    assert [mail.to[0] for mail in mailoutbox] == [manager.user.email]
    assert "w grafiku jest nowe wolne" in mailoutbox[0].body
    assert "Rodzaj: Zwolnienie lekarskie" in mailoutbox[0].body


def test_a_person_requests_time_off_only_for_herself(api_client_for, tenant_a, ola, ewa):
    client = own_client(api_client_for, tenant_a, ola)

    assert request(client, ewa, feb(3)).status_code == 403
    assert not TimeOff.objects.exists()


def test_requests_need_an_account_linked_to_a_person(api_client_for, tenant_a, ola):
    client = api_client_for(tenant_a, role=Role.RECEPTION)

    assert request(client, ola, feb(3)).status_code == 403


@pytest.mark.parametrize(
    ("first", "last", "field"),
    [
        (feb(5), feb(3), "last_day"),
        (feb(1), dt.date(2028, 2, 2), "last_day"),
    ],
)
def test_the_days_must_make_sense(owner, ola, first, last, field):
    response = request(owner, ola, first, last)

    assert response.status_code == 400
    assert list(response.json()) == [field]


def test_a_year_is_the_longest_time_off(owner, ola):
    assert request(owner, ola, feb(1), dt.date(2028, 2, 1)).status_code == 201


def test_time_off_cannot_overlap_waiting_or_approved_time_off(owner, ola, ewa):
    time_off(ola, feb(3), feb(5), status=TimeOffStatus.REQUESTED)
    time_off(ola, feb(10), status=TimeOffStatus.REJECTED)
    time_off(ola, feb(11), status=TimeOffStatus.CANCELLED)

    clash = request(owner, ola, feb(5), feb(8))

    assert clash.status_code == 400
    assert clash.json() == {"first_day": ["Ta osoba ma już wolne w części tych dni."]}
    assert request(owner, ola, feb(10), feb(11)).status_code == 201
    assert request(owner, ewa, feb(3)).status_code == 201


def test_an_inactive_person_gets_no_time_off(owner, ola):
    ola.is_active = False
    ola.save()

    response = request(owner, ola, feb(3))

    assert response.json() == {"staff_member": ["Ta osoba jest już nieaktywna."]}


def test_a_person_of_another_business_is_not_found(owner, tenant_b):
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Obca")

    response = request(owner, stranger, feb(3))

    assert response.status_code == 400
    assert list(response.json()) == ["staff_member"]


def test_a_planner_approves_or_rejects_a_request(owner, ola):
    first = time_off(ola, feb(3), status=TimeOffStatus.REQUESTED)
    second = time_off(ola, feb(10), status=TimeOffStatus.REQUESTED)

    approved = owner.post(detail("approve", first))
    rejected = owner.post(detail("reject", second))

    assert approved.json()["status"] == "approved"
    assert approved.json()["decided_by"]["email"] == owner.user.email
    assert rejected.json()["status"] == "rejected"
    first.refresh_from_db()
    assert first.decided_at is not None


def test_a_decision_is_made_once(owner, ola):
    row = time_off(ola, feb(3), status=TimeOffStatus.APPROVED)

    response = owner.post(detail("reject", row))

    assert response.status_code == 400
    assert response.json() == ["Ten wniosek został już rozpatrzony."]
    row.refresh_from_db()
    assert row.status == TimeOffStatus.APPROVED


def test_a_person_cannot_approve_her_own_request(api_client_for, tenant_a, ola):
    client = own_client(api_client_for, tenant_a, ola)
    row = time_off(ola, feb(3), status=TimeOffStatus.REQUESTED)

    assert client.post(detail("approve", row)).status_code == 403
    assert client.post(detail("reject", row)).status_code == 403
    row.refresh_from_db()
    assert row.status == TimeOffStatus.REQUESTED


def test_a_planner_cannot_decide_for_another_business(api_client_for, tenant_b, ola):
    row = time_off(ola, feb(3), status=TimeOffStatus.REQUESTED)
    stranger = api_client_for(tenant_b, role=Role.OWNER)

    assert stranger.post(detail("approve", row)).status_code == 404
    assert stranger.post(detail("cancel", row)).status_code == 404


def test_a_person_cancels_her_own_time_off_until_it_starts(api_client_for, tenant_a, ola):
    client = own_client(api_client_for, tenant_a, ola)
    today = timezone.localdate(timezone=WARSAW)
    waiting = time_off(ola, today - dt.timedelta(days=3), status=TimeOffStatus.REQUESTED)
    later = time_off(ola, today + dt.timedelta(days=5))
    started = time_off(ola, today, today + dt.timedelta(days=2))

    assert client.post(detail("cancel", waiting)).json()["status"] == "cancelled"
    assert client.post(detail("cancel", later)).json()["status"] == "cancelled"
    response = client.post(detail("cancel", started))

    assert response.status_code == 400
    started.refresh_from_db()
    assert started.status == TimeOffStatus.APPROVED


def test_a_planner_cancels_anyones_time_off_but_not_twice(owner, ola):
    today = timezone.localdate(timezone=WARSAW)
    started = time_off(ola, today - dt.timedelta(days=1), today + dt.timedelta(days=1))
    rejected = time_off(ola, today + dt.timedelta(days=9), status=TimeOffStatus.REJECTED)

    assert owner.post(detail("cancel", started)).json()["status"] == "cancelled"
    assert owner.post(detail("cancel", started)).status_code == 400
    assert owner.post(detail("cancel", rejected)).status_code == 400


def test_a_person_cannot_cancel_someone_elses_time_off(api_client_for, tenant_a, ola, ewa):
    client = own_client(api_client_for, tenant_a, ola)
    row = time_off(ewa, timezone.localdate(timezone=WARSAW) + dt.timedelta(days=5))

    # Someone else's time off is not even found.
    assert client.post(detail("cancel", row)).status_code == 404


def test_a_person_sees_only_her_own_time_off(api_client_for, tenant_a, ola, ewa):
    client = own_client(api_client_for, tenant_a, ola)
    mine = time_off(ola, feb(1), status=TimeOffStatus.REJECTED, note="moje")
    hers = time_off(ewa, feb(2), note="prywatne")
    time_off(ewa, feb(3), status=TimeOffStatus.REQUESTED)

    rows = client.get(reverse(LIST)).json()

    assert [(row["id"], row["note"]) for row in rows] == [(mine.pk, "moje")]
    assert hers.pk not in [
        row["id"] for row in client.get(reverse(LIST), {"status": "approved"}).json()
    ]


def test_a_planner_sees_everything(owner, ola, ewa):
    time_off(ola, feb(1), status=TimeOffStatus.REJECTED)
    time_off(ewa, feb(2), note="prywatne")
    time_off(ewa, feb(3), status=TimeOffStatus.REQUESTED)

    rows = owner.get(reverse(LIST)).json()

    assert [row["first_day"] for row in rows] == ["2027-02-03", "2027-02-02", "2027-02-01"]
    assert rows[1]["note"] == "prywatne"


def test_the_list_filters_by_month_person_and_status(owner, ola, ewa):
    january_to_february = time_off(ola, dt.date(2027, 1, 30), feb(2))
    waiting = time_off(ola, feb(10), status=TimeOffStatus.REQUESTED)
    time_off(ewa, feb(12))
    time_off(ola, dt.date(2027, 3, 1))

    def ids(**params):
        return [row["id"] for row in owner.get(reverse(LIST), params).json()]

    assert len(ids(month="2027-02")) == 3
    assert ids(month="2027-02", staff_member=ola.pk) == [waiting.pk, january_to_february.pk]
    assert ids(status="requested") == [waiting.pk]


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"month": "2027-13"}, "month"),
        ({"staff_member": "x"}, "staff_member"),
        ({"status": "x"}, "status"),
    ],
)
def test_wrong_filters_are_rejected(owner, params, field):
    response = owner.get(reverse(LIST), params)

    assert response.status_code == 400
    assert list(response.json()) == [field]


def test_the_history_shows_the_decision(owner, ola):
    row = time_off(ola, feb(3), status=TimeOffStatus.REQUESTED)
    owner.post(detail("approve", row))

    entries = owner.get(detail("history", row)).json()

    assert entries[0]["changes"][0]["field"] == "status"


def test_approved_time_off_means_not_working_and_keeps_the_shifts(tenant_a, ola):
    WorkShift.objects.create(
        tenant=tenant_a, staff_member=ola, date=feb(3), start_time=dt.time(8), end_time=dt.time(16)
    )
    row = time_off(ola, feb(3), status=TimeOffStatus.REQUESTED)

    assert is_working(ola, at(feb(3), 9), at(feb(3), 10))
    row.status = TimeOffStatus.APPROVED
    row.save()
    assert not is_working(ola, at(feb(3), 9), at(feb(3), 10))
    row.status = TimeOffStatus.CANCELLED
    row.save()
    assert is_working(ola, at(feb(3), 9), at(feb(3), 10))
    assert WorkShift.objects.filter(staff_member=ola).count() == 1


def test_copying_a_month_skips_days_off(owner, tenant_a, ola):
    for day in (1, 8):
        WorkShift.objects.create(
            tenant=tenant_a,
            staff_member=ola,
            date=feb(day),
            start_time=dt.time(8),
            end_time=dt.time(16),
        )
    time_off(ola, dt.date(2027, 3, 1))

    response = owner.post(reverse("shift-copy-month"), {"month": "2027-03"}, format="json")

    assert response.json() == {"copied": 1, "skipped": 1}
    assert WorkShift.objects.filter(staff_member=ola, date__month=3).get().date == dt.date(
        2027, 3, 8
    )


def test_only_the_person_and_planners_see_the_history(api_client_for, tenant_a, owner, ola, ewa):
    client = own_client(api_client_for, tenant_a, ola)
    mine = time_off(ola, feb(3), note="moje")
    hers = time_off(ewa, feb(4), note="prywatne")

    assert client.get(detail("history", mine)).status_code == 200
    assert client.get(detail("history", hers)).status_code == 404
    assert owner.get(detail("history", hers)).status_code == 200


# --- Days off in the schedule grid ---------------------------------------------------------------

ABSENCES = "time-off-absences"


def absences(client, month="2027-02"):
    return client.get(reverse(ABSENCES), {"month": month}).json()


@pytest.fixture
def february_off(ola, ewa, tenant_b):
    time_off(ola, feb(3), feb(4))
    sick = time_off(ewa, dt.date(2027, 1, 30), feb(1))
    sick.kind = TimeOffKind.SICK_LEAVE
    sick.save()
    time_off(ewa, feb(10), status=TimeOffStatus.REQUESTED)
    time_off(ola, dt.date(2027, 3, 1))
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Obca")
    time_off(stranger, feb(5))


def test_planners_see_everyones_days_off_with_the_kind(owner, ola, ewa, february_off):
    assert absences(owner) == [
        {
            "staff_member": ewa.pk,
            "first_day": "2027-01-30",
            "last_day": "2027-02-01",
            "kind": "sick_leave",
        },
        {
            "staff_member": ola.pk,
            "first_day": "2027-02-03",
            "last_day": "2027-02-04",
            "kind": "vacation",
        },
    ]


def test_reception_sees_everyones_days_off_but_only_its_own_kind(
    api_client_for, tenant_a, ola, ewa, february_off
):
    client = own_client(api_client_for, tenant_a, ola, role=Role.RECEPTION)

    assert [(row["staff_member"], row["kind"]) for row in absences(client)] == [
        (ewa.pk, None),
        (ola.pk, "vacation"),
    ]


def test_staff_see_only_their_own_days_off(api_client_for, tenant_a, ola, february_off):
    client = own_client(api_client_for, tenant_a, ola)

    assert [row["staff_member"] for row in absences(client)] == [ola.pk]


def test_time_off_needs_a_schedule_flag(api_client_for, tenant_a, ola):
    row = time_off(ola, feb(3), status=TimeOffStatus.REQUESTED)
    body = {"staff_member": ola.pk, "first_day": feb(8), "last_day": feb(8), "kind": "vacation"}
    staff = own_client(api_client_for, tenant_a, ola, permissions=[])

    assert staff.get(reverse(LIST)).status_code == 403
    assert staff.get(reverse(ABSENCES), {"month": "2027-02"}).status_code == 403
    assert staff.post(reverse(LIST), body, format="json").status_code == 403
    assert staff.post(detail("cancel", row)).status_code == 403

    # Seeing everyone's schedule is not asking for time off.
    viewer = own_client(api_client_for, tenant_a, ola, permissions=[Perm.VIEW_ALL_SCHEDULES])
    assert viewer.get(reverse(LIST)).status_code == 200
    assert viewer.post(reverse(LIST), body, format="json").status_code == 403
    assert viewer.post(detail("cancel", row)).status_code == 403


def test_days_off_need_a_month(owner):
    for params in ({}, {"month": "2027-13"}):
        response = owner.get(reverse(ABSENCES), params)
        assert response.status_code == 400
        assert list(response.json()) == ["month"]
