"""Calendar blocks with repeats (BLK-1, DECISIONS.md "Calendar blocks", ADR 010)."""

# The messages use the en dash of time ranges, as the calendar shows them.
# ruff: noqa: RUF001, F811
import datetime as dt
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse

from bookings.tests.conftest import MONDAY, at, salon  # noqa: F401 (a fixture)
from core.models import Membership, Perm, Role
from scheduling.blocks import RuleError, parse_rule
from scheduling.models import BlockKind, CalendarBlock, CalendarBlockException

pytestmark = pytest.mark.django_db

WARSAW = ZoneInfo("Europe/Warsaw")
BLOCKS = "block-list"
KINDS = "block-kind-list"
CALENDAR = "schedule-calendar"


def detail(block_id):
    return reverse("block-detail", kwargs={"pk": block_id})


def scoped(block_id, scope, start=None):
    params = {"scope": scope} | ({"occurrence_start": start} if start else {})
    return f"{detail(block_id)}?{urlencode(params)}"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def meeting(owner, tenant_a):
    """The team meeting on the last Monday of each month, 9:00-10:00, from March 2027."""
    kinds = owner.get(reverse(KINDS)).json()
    kind = next(kind for kind in kinds if kind["name"] == "Zebranie zespołu")
    response = owner.post(
        reverse(BLOCKS),
        {
            "kind": kind["id"],
            "starts_at": at(9, date=dt.date(2027, 3, 29)).isoformat(),
            "ends_at": at(10, date=dt.date(2027, 3, 29)).isoformat(),
            "whole_team": True,
            "rrule": "FREQ=MONTHLY;BYDAY=-1MO",
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    return response.json()


def blocks_between(client, first, last):
    response = client.get(reverse(CALENDAR), {"start": first, "end": last})
    assert response.status_code == 200, response.json()
    return response.json()["blocks"]


def local(value):
    return dt.datetime.fromisoformat(value).astimezone(WARSAW)


def starts(blocks):
    return [local(block["starts_at"]).strftime("%Y-%m-%d %H:%M") for block in blocks]


@pytest.mark.parametrize(
    ("text", "normal"),
    [
        ("FREQ=DAILY", "FREQ=DAILY"),
        ("freq=weekly;byday=th,mo", "FREQ=WEEKLY;BYDAY=MO,TH"),
        ("FREQ=MONTHLY;BYMONTHDAY=1;UNTIL=20271231", "FREQ=MONTHLY;BYMONTHDAY=1;UNTIL=20271231"),
        ("RRULE:FREQ=MONTHLY;BYDAY=-1MO", "FREQ=MONTHLY;BYDAY=-1MO"),
    ],
)
def test_the_rule_subset_is_accepted(text, normal):
    assert parse_rule(text).text() == normal


@pytest.mark.parametrize(
    "text",
    [
        "FREQ=YEARLY",
        "FREQ=WEEKLY",
        "FREQ=DAILY;INTERVAL=2",
        "FREQ=WEEKLY;BYDAY=MO;COUNT=3",
        "FREQ=MONTHLY;BYDAY=MO",
        "FREQ=MONTHLY;BYDAY=5MO",
        "FREQ=MONTHLY;BYMONTHDAY=32",
        "FREQ=MONTHLY;BYDAY=-1MO;BYMONTHDAY=1",
        "FREQ=DAILY;UNTIL=soon",
    ],
)
def test_other_rules_are_refused(text):
    with pytest.raises(RuleError):
        parse_rule(text)


def test_a_new_business_gets_the_seeded_kinds(owner):
    kinds = owner.get(reverse(KINDS)).json()

    assert [(kind["name"], kind["default_minutes"]) for kind in kinds] == [
        ("Przerwa", 30),
        ("Zebranie zespołu", 60),
        ("Szkolenie", None),
        ("Inne", None),
    ]


def test_kinds_are_a_setting_and_a_used_kind_is_archived_not_deleted(
    owner, api_client_for, tenant_a, meeting
):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    assert reception.get(reverse(KINDS)).status_code == 200
    assert reception.post(reverse(KINDS), {"name": "Sprzątanie"}).status_code == 403
    assert api_client_for(tenant_a, role=Role.STAFF).get(reverse(KINDS)).status_code == 403

    created = owner.post(reverse(KINDS), {"name": "Sprzątanie", "color": "#12b886"})
    used = owner.delete(reverse("block-kind-detail", kwargs={"pk": meeting["kind"]}))
    unused = owner.delete(reverse("block-kind-detail", kwargs={"pk": created.json()["id"]}))

    assert created.json()["color"] == "#12B886"
    assert used.status_code == 400
    assert unused.status_code == 204
    assert owner.post(reverse(KINDS), {"name": "przerwa"}).status_code == 400


def test_the_last_monday_meeting_shows_on_the_right_days_for_everyone(owner, meeting):
    blocks = blocks_between(owner, dt.date(2027, 3, 1), dt.date(2027, 4, 11))
    later = blocks_between(owner, dt.date(2027, 5, 1), dt.date(2027, 6, 11))

    assert starts(blocks) == ["2027-03-29 09:00"]
    assert starts(later) == ["2027-05-31 09:00"]
    assert blocks[0]["whole_team"] and blocks[0]["staff_members"] == []
    assert blocks[0]["title"] == "Zebranie zespołu"
    assert blocks[0]["original_start"] == blocks[0]["starts_at"]


def test_a_weekly_block_keeps_its_hour_over_the_daylight_saving_change(owner, tenant_a, salon):
    """Poland moves the clock on Sunday 28 March 2027."""
    kind = BlockKind.objects.create(tenant=tenant_a, name="Rolki")
    owner.post(
        reverse(BLOCKS),
        {
            "kind": kind.pk,
            "starts_at": at(9, date=dt.date(2027, 3, 22)).isoformat(),
            "ends_at": at(10, date=dt.date(2027, 3, 22)).isoformat(),
            "staff_members": [salon.ania.pk],
            "rrule": "FREQ=WEEKLY;BYDAY=MO",
        },
        format="json",
    )

    blocks = blocks_between(owner, dt.date(2027, 3, 22), dt.date(2027, 4, 4))

    assert starts(blocks) == ["2027-03-22 09:00", "2027-03-29 09:00"]
    utc = [dt.datetime.fromisoformat(block["starts_at"]).astimezone(dt.UTC) for block in blocks]
    assert [moment.hour for moment in utc] == [8, 7]


def test_a_block_warns_and_blocks_free_slots(owner, salon, meeting):
    monday = dt.date(2027, 3, 29)
    salon.shift(salon.ania, date=monday)
    item = {
        "service": salon.manicure.pk,
        "staff_member": salon.ania.pk,
        "starts_at": at(9, 30, monday).isoformat(),
    }

    plan = owner.post(reverse("booking-check"), {"items": [item]}, format="json").json()
    slots = owner.get(
        reverse("booking-free-slots"),
        {"staff_member": salon.ania.pk, "service": salon.manicure.pk, "date": monday},
    ).json()

    assert [(warning["code"], warning["message"]) for warning in plan["warnings"]] == [
        ("blocked", "Ania Kowal ma blokadę: Zebranie zespołu 9:00–10:00.")
    ]
    first = local(slots[0]["starts_at"])
    assert (first.hour, first.minute) == (10, 0)


def test_booking_over_a_block_needs_the_override(owner, api_client_for, tenant_a, salon, meeting):
    monday = dt.date(2027, 3, 29)
    salon.shift(salon.ania, date=monday)
    body = {
        "client": salon.zofia.pk,
        "items": [
            {
                "service": salon.manicure.pk,
                "staff_member": salon.ania.pk,
                "starts_at": at(9, 30, monday).isoformat(),
            }
        ],
        "accept_warnings": True,
    }
    reception = api_client_for(tenant_a, role=Role.RECEPTION)

    refused = reception.post(reverse("booking-list"), body, format="json")
    saved = owner.post(reverse("booking-list"), body, format="json")

    assert refused.status_code == 400
    assert saved.status_code == 201
    assert saved.json()["overridden_rules"] == ["blocked"]


def test_changing_only_this_occurrence_makes_an_exception(owner, meeting):
    april = local_iso(2027, 4, 26, 9)
    moved = owner.patch(
        scoped(meeting["id"], "this", april),
        {"starts_at": local_iso(2027, 4, 26, 13), "ends_at": local_iso(2027, 4, 26, 14)},
        format="json",
    )

    blocks = blocks_between(owner, dt.date(2027, 4, 20), dt.date(2027, 5, 31))

    assert moved.status_code == 200, moved.json()
    assert starts(blocks) == ["2027-04-26 13:00", "2027-05-31 09:00"]
    assert blocks[0]["moved"]
    assert local(blocks[0]["original_start"]) == dt.datetime(2027, 4, 26, 9, tzinfo=WARSAW)
    assert CalendarBlock.objects.count() == 1


def test_a_single_occurrence_with_another_title_becomes_its_own_block(owner, meeting):
    april = local_iso(2027, 4, 26, 9)
    response = owner.patch(
        scoped(meeting["id"], "this", april),
        {"title": "Zebranie z księgową"},
        format="json",
    )

    blocks = blocks_between(owner, dt.date(2027, 4, 20), dt.date(2027, 5, 31))

    assert response.json()["rrule"] == ""
    assert [(block["title"], block["rrule"]) for block in blocks] == [
        ("Zebranie z księgową", ""),
        ("Zebranie zespołu", "FREQ=MONTHLY;BYDAY=-1MO"),
    ]


def test_deleting_this_and_the_following_occurrences(owner, meeting):
    april = local_iso(2027, 4, 26, 9)
    may = local_iso(2027, 5, 31, 9)

    one = owner.delete(scoped(meeting["id"], "this", april))
    following = owner.delete(scoped(meeting["id"], "following", may))

    assert (one.status_code, following.status_code) == (204, 204)
    assert starts(blocks_between(owner, dt.date(2027, 3, 1), dt.date(2027, 4, 11))) == [
        "2027-03-29 09:00"
    ]
    assert blocks_between(owner, dt.date(2027, 4, 12), dt.date(2027, 5, 22)) == []
    assert blocks_between(owner, dt.date(2027, 5, 23), dt.date(2027, 7, 3)) == []
    assert CalendarBlock.objects.get().rrule == "FREQ=MONTHLY;BYDAY=-1MO;UNTIL=20270530"
    assert CalendarBlockException.objects.get().cancelled


def test_changing_the_following_occurrences_splits_the_series(owner, meeting):
    may = local_iso(2027, 5, 31, 9)
    response = owner.patch(
        scoped(meeting["id"], "following", may),
        {"starts_at": local_iso(2027, 5, 31, 8), "ends_at": local_iso(2027, 5, 31, 9)},
        format="json",
    )

    blocks = blocks_between(owner, dt.date(2027, 4, 20), dt.date(2027, 5, 31))
    later = blocks_between(owner, dt.date(2027, 6, 1), dt.date(2027, 7, 1))

    assert response.status_code == 200, response.json()
    assert starts(blocks) == ["2027-04-26 09:00", "2027-05-31 08:00"]
    assert starts(later) == ["2027-06-28 08:00"]
    assert CalendarBlock.objects.filter(is_archived=False).count() == 2


def test_changing_all_occurrences_moves_the_series(owner, meeting):
    april = local_iso(2027, 4, 26, 9)
    response = owner.patch(
        scoped(meeting["id"], "all", april),
        {"starts_at": local_iso(2027, 4, 26, 15), "ends_at": local_iso(2027, 4, 26, 16, 30)},
        format="json",
    )

    blocks = blocks_between(owner, dt.date(2027, 3, 1), dt.date(2027, 4, 11))

    assert response.status_code == 200, response.json()
    assert starts(blocks) == ["2027-03-29 15:00"]
    assert local(blocks[0]["ends_at"]).strftime("%H:%M") == "16:30"


def test_an_occurrence_must_exist(owner, meeting):
    response = owner.delete(scoped(meeting["id"], "this", local_iso(2027, 4, 27, 9)))

    assert response.status_code == 400
    assert "occurrence_start" in response.json()


@pytest.mark.parametrize("rrule", ["FREQ=YEARLY", "FREQ=DAILY;COUNT=3"])
def test_the_api_refuses_other_rules(owner, tenant_a, salon, rrule):
    kind = BlockKind.objects.create(tenant=tenant_a, name="Rolki")
    response = owner.post(
        reverse(BLOCKS),
        {
            "kind": kind.pk,
            "starts_at": at(9).isoformat(),
            "ends_at": at(10).isoformat(),
            "staff_members": [salon.ania.pk],
            "rrule": rrule,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "rrule" in response.json()


def test_an_all_day_block_runs_from_midnight_to_midnight(owner, tenant_a, salon):
    kind = BlockKind.objects.create(tenant=tenant_a, name="Szkolenie wyjazdowe")
    response = owner.post(
        reverse(BLOCKS),
        {
            "kind": kind.pk,
            "starts_at": at(13).isoformat(),
            "ends_at": at(14).isoformat(),
            "all_day": True,
            "staff_members": [salon.ania.pk],
        },
        format="json",
    )

    block = response.json()
    assert (local(block["starts_at"]).hour, local(block["ends_at"]).date()) == (
        0,
        MONDAY + dt.timedelta(days=1),
    )


def test_staff_add_blocks_only_for_themselves(api_client_for, tenant_a, salon):
    staff = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_OWN_SCHEDULE])
    salon.ania.membership = Membership.objects.get(user=staff.user)
    salon.ania.save()
    kind = BlockKind.objects.create(tenant=tenant_a, name="Lekarz")
    body = {"kind": kind.pk, "starts_at": at(12).isoformat(), "ends_at": at(13).isoformat()}

    own = staff.post(reverse(BLOCKS), {**body, "staff_members": [salon.ania.pk]}, format="json")
    other = staff.post(reverse(BLOCKS), {**body, "staff_members": [salon.ola.pk]}, format="json")
    team = staff.post(reverse(BLOCKS), {**body, "whole_team": True}, format="json")
    nobody = api_client_for(tenant_a, role=Role.STAFF, permissions=[])
    none = nobody.post(reverse(BLOCKS), {**body, "staff_members": [salon.ola.pk]}, format="json")

    assert own.status_code == 201
    assert (other.status_code, team.status_code, none.status_code) == (403, 403, 403)
    assert staff.delete(detail(own.json()["id"])).status_code == 204


def test_a_block_needs_people_or_the_whole_team(owner, tenant_a, salon):
    kind = BlockKind.objects.create(tenant=tenant_a, name="Rolki")
    body = {"kind": kind.pk, "starts_at": at(12).isoformat(), "ends_at": at(13).isoformat()}

    nobody = owner.post(reverse(BLOCKS), body, format="json")
    both = owner.post(
        reverse(BLOCKS),
        {**body, "whole_team": True, "staff_members": [salon.ola.pk]},
        format="json",
    )
    too_long = owner.post(
        reverse(BLOCKS),
        {
            **body,
            "staff_members": [salon.ola.pk],
            "ends_at": at(13, date=MONDAY + dt.timedelta(days=2)).isoformat(),
        },
        format="json",
    )

    assert (nobody.status_code, both.status_code, too_long.status_code) == (400, 400, 400)


def test_changed_since_names_the_changed_blocks(owner, meeting):
    before = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    owner.delete(scoped(meeting["id"], "all"))

    response = owner.get(reverse(CALENDAR), {"changed_since": before.isoformat()})
    future = owner.get(
        reverse(CALENDAR), {"changed_since": (before + dt.timedelta(hours=1)).isoformat()}
    )

    assert [block["id"] for block in response.json()["changed_blocks"]] == [meeting["id"]]
    assert future.json()["changed_blocks"] == []


def local_iso(year, month, day, hour, minute=0):
    return dt.datetime(year, month, day, hour, minute, tzinfo=WARSAW).isoformat()
