# The messages use the en dash of time ranges, as the calendar shows them.
# ruff: noqa: RUF001
import datetime as dt
from itertools import permutations
from typing import Any

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking, BookingStatus
from bookings.visits import CORRECTIONS, TRANSITIONS
from clients.models import Client
from core.models import Membership, Perm, Role
from core.tests.helpers import BOOKING_STAFF
from scheduling.models import ClosedDay, TimeOff, TimeOffKind, TimeOffStatus, WorkShift
from services.models import Resource, ResourceType
from staff.models import StaffMember, StaffService, StaffStation

from .conftest import MONDAY, at

pytestmark = pytest.mark.django_db

LIST = "booking-list"
TUESDAY = MONDAY + dt.timedelta(days=1)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


def book(api, salon, start=None, person=None, service=None, client=None, accept=False, **item):
    body = {
        "client": (client or salon.zofia).pk,
        "items": [
            {
                "service": (service or salon.manicure).pk,
                "staff_member": (person or salon.ania).pk,
                "starts_at": (start or at(10)).isoformat(),
                **item,
            }
        ],
    }
    if accept:
        body["accept_warnings"] = True
    return api.post(reverse(LIST), body, format="json")


def detail(booking_id, name="booking-detail"):
    return reverse(name, kwargs={"pk": booking_id})


def set_status(api, booking, status, reason="", version=None):
    body = {"version": version or booking["version"], "status": status, "cancel_reason": reason}
    return api.post(detail(booking["id"], "booking-set-status"), body, format="json")


def time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value)


# --- Booking and choosing a station ------------------------------------------------------------


def test_a_busy_own_station_gives_the_next_own_one_then_any_other(owner, salon):
    """FIX-10: Ania has two tables of her own; table 1 is free, but nobody's."""
    table_3, table_4 = (
        Resource.objects.create(
            tenant=salon.tenant, resource_type=salon.tables, name=f"Manicure {number}"
        )
        for number in (3, 4)
    )
    StaffStation.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, resource_type=salon.tables, resource=table_4
    )

    def station(start):
        response = book(owner, salon, start=start)
        assert response.status_code == 201, response.json()
        return response.json()["items"][0]["resource"]

    assert station(at(9)) == salon.table_2.pk
    book(owner, salon, start=at(10), person=salon.ola, resource=salon.table_2.pk)
    assert station(at(10)) == table_4.pk
    book(owner, salon, start=at(11), person=salon.ola, resource=salon.table_2.pk)
    table_4.is_archived = True
    table_4.save()
    assert station(at(11)) in {salon.table_1.pk, table_3.pk}


def test_a_visit_gets_its_end_price_and_the_persons_own_table(owner, salon):
    response = book(owner, salon)

    assert response.status_code == 201, response.json()
    body = response.json()
    item = body["items"][0]
    assert (time(item["starts_at"]), time(item["ends_at"])) == (at(10), at(11))
    assert (item["duration_minutes"], item["price"]) == (60, "120.00")
    assert item["resource"] == salon.table_2.pk
    assert (body["status"], body["version"], body["overridden_rules"]) == ("scheduled", 1, [])
    assert body["client_info"]["first_name"] == "Zofia"
    assert body["created_by"] == owner.user.pk


def test_a_later_price_change_does_not_alter_the_visit(owner, salon):
    booking = book(owner, salon).json()
    salon.manicure.price = 200
    salon.manicure.save()

    moved = owner.patch(
        detail(booking["id"]),
        {
            "version": 1,
            "items": [
                {
                    "service": salon.manicure.pk,
                    "staff_member": salon.ania.pk,
                    "starts_at": at(12).isoformat(),
                }
            ],
        },
        format="json",
    )

    assert moved.json()["items"][0]["price"] == "120.00"


def test_another_free_table_is_taken_when_her_own_is_busy(owner, salon):
    book(owner, salon, person=salon.ola, resource=salon.table_2.pk)

    response = book(owner, salon)

    assert response.json()["items"][0]["resource"] == salon.table_1.pk


def test_no_free_table_is_an_error_naming_the_tables(owner, salon):
    ewa = StaffMember.objects.create(tenant=salon.tenant, first_name="Ewa")
    StaffService.objects.create(tenant=salon.tenant, staff_member=ewa, service=salon.manicure)
    salon.shift(ewa)
    book(owner, salon)
    book(owner, salon, person=salon.ola)

    response = book(owner, salon, person=ewa, start=at(10, 30))

    assert response.status_code == 400
    assert response.json() == {
        "items": [
            "Wszystkie stanowiska typu Manicure są zajęte 10:30–11:30 (Manicure 1, Manicure 2)."
        ]
    }


def test_a_chosen_table_must_be_free_and_of_the_right_type(owner, salon):
    book(owner, salon, person=salon.ola, resource=salon.table_1.pk)
    chairs = ResourceType.objects.create(tenant=salon.tenant, name="Pedicure")
    chair = Resource.objects.create(tenant=salon.tenant, resource_type=chairs, name="Fotel 1")

    busy = book(owner, salon, start=at(10, 30), resource=salon.table_1.pk)
    wrong = book(owner, salon, start=at(12), resource=chair.pk)

    assert busy.json() == {"items": ["Manicure 1 jest zajęte 10:30–11:30."]}
    assert wrong.json() == {"items": ["Fotel 1 nie jest stanowiskiem typu Manicure."]}


def test_a_person_never_has_two_visits_at_once(owner, salon):
    book(owner, salon, service=salon.consultation, duration_minutes=60)

    overlapping = book(
        owner, salon, start=at(10, 30), service=salon.consultation, duration_minutes=30
    )
    right_after = book(owner, salon, start=at(11), service=salon.consultation, duration_minutes=30)

    assert overlapping.status_code == 400
    assert overlapping.json() == {"items": ["Ania Kowal ma już wizytę 10:00–11:00."]}
    assert right_after.status_code == 201


def test_a_service_without_a_length_needs_one(owner, salon):
    response = book(owner, salon, service=salon.consultation)

    assert response.json() == {"items": ["Podaj czas trwania wizyty."]}


@pytest.mark.parametrize("status", ["cancelled_client", "no_show"])
def test_a_cancelled_or_missed_visit_frees_the_slot(owner, salon, status):
    booking = book(owner, salon).json()
    set_status(owner, booking, status, reason="client" if status == "cancelled_client" else "")

    assert book(owner, salon, client=salon.iwona).status_code == 201


# --- Rules 3 and 4: warnings -------------------------------------------------------------------


def take_day_off(salon):
    TimeOff.objects.create(
        tenant=salon.tenant,
        staff_member=salon.ania,
        first_day=MONDAY,
        last_day=MONDAY,
        kind=TimeOffKind.VACATION,
        status=TimeOffStatus.APPROVED,
    )


def close_the_salon(salon):
    ClosedDay.objects.create(tenant=salon.tenant, date=MONDAY, name="Remont")


def work_early(salon):
    salon.shift(salon.ania, start=dt.time(6), end=dt.time(9))


WARNINGS = [
    (
        None,
        at(16, 30),
        {},
        "outside_shift",
        "Ania Kowal pracuje tego dnia 9:00–17:00. Wizyta wychodzi poza grafik.",
    ),
    (None, at(10, date=TUESDAY), {}, "no_shift", "Ania Kowal nie pracuje tego dnia."),
    (take_day_off, at(10), {}, "time_off", "Ania Kowal ma tego dnia wolne."),
    (close_the_salon, at(10), {}, "closed", "W tym dniu salon jest zamknięty."),
    (work_early, at(7), {}, "outside_opening_hours", "W tym dniu salon jest otwarty 8:00–19:00."),
    (
        None,
        at(10),
        {"service": "pedicure"},
        "not_assigned",
        "Ania Kowal nie wykonuje usługi Pedicure.",
    ),
]


@pytest.mark.parametrize(("setup", "start", "extra", "code", "message"), WARNINGS)
def test_rules_3_and_4_are_warnings_the_owner_can_save_over(
    owner, salon, setup, start, extra, code, message
):
    if setup:
        setup(salon)
    service = getattr(salon, extra.get("service", "manicure"))

    refused = book(owner, salon, start=start, service=service)
    saved = book(owner, salon, start=start, service=service, accept=True)

    assert refused.status_code == 400
    assert refused.json() == {"warnings": [message]}
    assert saved.status_code == 201
    assert saved.json()["overridden_rules"] == [code]


def test_a_visit_may_end_and_start_exactly_at_the_shift_edges(owner, salon):
    """The salon saw a warning at 11:30 against 11:31 (FIX-6): shifts are half-open ranges."""
    WorkShift.objects.filter(staff_member=salon.ania).delete()
    salon.shift(salon.ania, end=dt.time(11, 30))
    salon.shift(salon.ania, start=dt.time(12, 30), end=dt.time(17))

    def warnings(start):
        item = {"service": salon.manicure.pk, "staff_member": salon.ania.pk}
        body = {"items": [item | {"starts_at": start.isoformat()}]}
        plan = owner.post(reverse("booking-check"), body, format="json").json()
        return [warning["code"] for warning in plan["warnings"]]

    assert warnings(at(10, 30)) == []
    assert warnings(at(12, 30)) == []
    assert warnings(at(10, 31)) == ["outside_shift"]
    assert warnings(at(11, 30)) == ["outside_shift"]
    assert book(owner, salon, start=at(10, 30)).status_code == 201
    assert book(owner, salon, start=at(11, 30), accept=True).status_code == 201


def test_saving_over_warnings_needs_override_booking_rules(api_client_for, tenant_a, salon):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)

    response = book(reception, salon, service=salon.pedicure, accept=True)

    assert response.json() == {"accept_warnings": ["Nie możesz zapisać wizyty mimo ostrzeżeń."]}


def test_saving_over_warnings_is_in_the_visit_history(owner, salon):
    booking = book(owner, salon, service=salon.pedicure, accept=True).json()

    entries = owner.get(detail(booking["id"], "booking-history")).json()

    assert [entry["action"] for entry in entries] == ["created"]
    changes = {change["label"]: change["new"] for change in entries[0]["changes"]}
    assert changes["Zapisano mimo"] == "usługa nieprzypisana do osoby"
    assert changes["Usługa"] == "Pedicure"
    assert changes["Początek"] == "15.03.2027 10:00"


# --- Changing a visit --------------------------------------------------------------------------


def move(api, booking, start, person=None, accept=False):
    item = booking["items"][0]
    body = {
        "version": booking["version"],
        "accept_warnings": accept,
        "items": [
            {
                "service": item["service"],
                "staff_member": person.pk if person else item["staff_member"],
                "starts_at": start.isoformat(),
            }
        ],
    }
    return api.patch(detail(booking["id"]), body, format="json")


def test_a_visit_moves_over_its_own_old_time(owner, salon):
    booking = book(owner, salon).json()

    response = move(owner, booking, at(10, 30))

    assert response.status_code == 200, response.json()
    item = response.json()["items"][0]
    assert (time(item["starts_at"]), time(item["ends_at"])) == (at(10, 30), at(11, 30))
    assert response.json()["version"] == 2
    entries = owner.get(detail(booking["id"], "booking-history")).json()
    assert {(c["label"], c["old"], c["new"]) for c in entries[0]["changes"]} == {
        ("Początek", "15.03.2027 10:00", "15.03.2027 10:30"),
        ("Koniec", "15.03.2027 11:00", "15.03.2027 11:30"),
    }


def test_a_visit_cannot_move_onto_a_busy_person(owner, salon):
    book(owner, salon, person=salon.ola)
    booking = book(owner, salon, start=at(12)).json()

    response = move(owner, booking, at(10), person=salon.ola)

    assert response.json() == {"items": ["Ola Nowak ma już wizytę 10:00–11:00."]}


def test_an_edit_from_an_old_version_gets_409_with_the_current_visit(owner, salon):
    booking = book(owner, salon).json()
    url = detail(booking["id"])
    owner.patch(url, {"version": 1, "note": "Lakier czerwony"}, format="json")

    stale = owner.patch(url, {"version": 1, "note": "Lakier różowy"}, format="json")

    assert stale.status_code == 409
    assert (stale.json()["note"], stale.json()["version"]) == ("Lakier czerwony", 2)
    assert set_status(owner, booking, "confirmed", version=1).status_code == 409


def test_only_planned_visits_can_be_moved(owner, salon):
    booking = book(owner, salon).json()
    cancelled = set_status(owner, booking, "cancelled_salon", reason="salon").json()

    response = move(owner, cancelled, at(12))

    assert response.json() == {
        "status": ["Przenieść można tylko zaplanowaną wizytę. Najpierw ją przywróć."]
    }


# --- Statuses ----------------------------------------------------------------------------------


def booking_with_status(owner, salon, status) -> Any:
    booking = book(owner, salon).json()
    record = Booking.objects.get(pk=booking["id"])
    record.status = status
    record.save()
    for item in record.items.all():
        item.is_active = record.is_active
        item.save()
    return owner.get(detail(booking["id"])).json()


@pytest.mark.parametrize(("old", "new"), list(permutations(BookingStatus.values, 2)))
def test_status_transitions(owner, salon, old, new):
    booking = booking_with_status(owner, salon, old)
    allowed = new in TRANSITIONS[old] | CORRECTIONS.get(old, frozenset())
    reason = "other" if new.startswith("cancelled") else ""

    response = set_status(owner, booking, new, reason=reason)

    assert response.status_code == (200 if allowed else 400), response.json()
    if allowed:
        assert response.json()["status"] == new
        record = Booking.objects.get(pk=booking["id"])
        assert all(item.is_active == record.is_active for item in record.items.all())
        assert (record.status_changed_by, record.version) == (owner.user, booking["version"] + 1)


def test_corrections_need_correct_bookings(api_client_for, tenant_a, owner, salon):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    booking = booking_with_status(owner, salon, "completed")

    assert set_status(reception, booking, "scheduled").status_code == 403
    assert set_status(owner, booking, "scheduled").status_code == 200


def test_only_the_owner_deletes_a_visit(api_client_for, tenant_a, owner, salon):
    manager = api_client_for(tenant_a, role=Role.MANAGER)
    booking = book(owner, salon).json()

    assert set_status(manager, booking, "deleted").status_code == 403
    assert set_status(owner, booking, "deleted").status_code == 200
    assert owner.get(reverse(LIST)).json()["results"] == []


def test_cancelling_needs_a_reason_that_fits(owner, salon):
    booking = book(owner, salon).json()

    assert set_status(owner, booking, "cancelled_client").json() == {
        "cancel_reason": ["Wybierz powód odwołania."]
    }
    assert set_status(owner, booking, "cancelled_client", reason="salon").json() == {
        "cancel_reason": ["Ten powód nie pasuje do statusu."]
    }
    cancelled = set_status(owner, booking, "cancelled_client", reason="rescheduled").json()
    assert (cancelled["status"], cancelled["cancel_reason"]) == ("cancelled_client", "rescheduled")


def test_a_restored_visit_drops_the_reason(owner, salon):
    booking = book(owner, salon).json()
    cancelled = set_status(owner, booking, "cancelled_client", reason="client").json()

    restored = set_status(owner, cancelled, "scheduled").json()

    assert (restored["status"], restored["cancel_reason"]) == ("scheduled", "")


def test_a_visit_cannot_be_restored_into_a_taken_slot(owner, salon):
    booking = book(owner, salon, service=salon.consultation, duration_minutes=60).json()
    cancelled = set_status(owner, booking, "cancelled_client", reason="client").json()
    book(owner, salon, client=salon.iwona, service=salon.consultation, duration_minutes=60)

    response = set_status(owner, cancelled, "scheduled")

    assert response.json() == {"items": ["Ania Kowal ma już wizytę 10:00–11:00."]}


# --- Permissions -------------------------------------------------------------------------------


@pytest.fixture
def ania_client(api_client_for, tenant_a, salon):
    """Ania's own account, with booking and checkout switched on."""
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=BOOKING_STAFF)
    salon.ania.membership = Membership.objects.get(user=client.user)
    salon.ania.save()
    return client


def test_staff_book_and_change_only_their_own_future_visits(ania_client, owner, salon):
    past = dt.date(2026, 1, 5)
    salon.shift(salon.ania, date=past)
    olas = book(owner, salon, person=salon.ola).json()

    assert book(ania_client, salon, start=at(12)).status_code == 201
    assert book(ania_client, salon, start=at(10), person=salon.ola).status_code == 403
    assert book(ania_client, salon, start=at(10, date=past)).status_code == 403
    # A colleague's visit is not even visible.
    assert set_status(ania_client, olas, "cancelled_client", reason="client").status_code == 404


def test_past_visits_need_manage_all_bookings(api_client_for, tenant_a, salon):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    past = dt.date(2026, 1, 5)
    salon.shift(salon.ola, date=past)

    response = book(reception, salon, start=at(10, date=past), person=salon.ola)

    assert response.status_code == 201, response.json()


def test_everyone_sees_the_calendar_but_booking_needs_a_flag(api_client_for, tenant_a, salon):
    viewer = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.EDIT_OWN_SCHEDULE])
    params = {"start": MONDAY, "end": MONDAY}

    assert viewer.get(reverse("booking-calendar"), params).status_code == 200
    assert book(viewer, salon).status_code == 403


# --- Calendar ----------------------------------------------------------------------------------


def calendar(api, **params):
    return api.get(reverse("booking-calendar"), params)


def test_the_calendar_lists_the_visits_of_the_days(owner, salon):
    monday = book(owner, salon).json()
    tuesday = book(owner, salon, start=at(10, date=TUESDAY), person=salon.ola, accept=True).json()
    cancelled = book(owner, salon, start=at(13)).json()
    set_status(owner, cancelled, "cancelled_client", reason="client")
    deleted = book(owner, salon, start=at(15)).json()
    set_status(owner, deleted, "deleted")

    one_day = calendar(owner, start=MONDAY, end=MONDAY).json()
    two_days = calendar(owner, start=MONDAY, end=TUESDAY).json()

    assert [booking["id"] for booking in one_day] == [monday["id"], cancelled["id"]]
    assert [booking["id"] for booking in two_days] == [monday["id"], tuesday["id"], cancelled["id"]]


def test_changed_since_returns_every_change_even_a_deleted_or_moved_visit(owner, salon):
    booking = book(owner, salon).json()
    untouched = book(owner, salon, person=salon.ola).json()
    since = timezone.now()

    assert calendar(owner, changed_since=since.isoformat()).json() == []
    moved = move(owner, booking, at(10, date=TUESDAY), accept=True).json()
    changed = calendar(owner, changed_since=since.isoformat()).json()

    assert moved["version"] == 2
    assert [item["id"] for item in changed] == [booking["id"]]
    assert untouched["id"] not in [item["id"] for item in changed]


def test_the_calendar_needs_a_short_range(owner):
    assert calendar(owner).status_code == 400
    end = MONDAY + dt.timedelta(days=42)
    assert calendar(owner, start=MONDAY, end=end).status_code == 400


def test_the_calendar_shows_only_the_own_business(owner, salon, tenant_b):
    own = book(owner, salon).json()
    stranger = Client.objects.create(tenant=tenant_b, first_name="Obca")
    Booking.objects.create(tenant=tenant_b, client=stranger)

    changed = calendar(owner, changed_since="2000-01-01T00:00:00Z").json()

    assert [booking["id"] for booking in changed] == [own["id"]]


def test_a_client_card_lists_her_visits(owner, salon):
    zofia = book(owner, salon).json()
    book(owner, salon, client=salon.iwona, person=salon.ola)

    response = owner.get(reverse(LIST), {"client": salon.zofia.pk})

    assert [booking["id"] for booking in response.json()["results"]] == [zofia["id"]]


# --- Check and free slots ----------------------------------------------------------------------


def test_check_says_what_saving_would_say_without_saving(owner, salon):
    book(owner, salon, person=salon.ola, resource=salon.table_1.pk)
    own = book(owner, salon, start=at(12)).json()
    items = [
        {
            "service": salon.pedicure.pk,
            "staff_member": salon.ola.pk,
            "starts_at": at(10).isoformat(),
        }
    ]

    plan = owner.post(reverse("booking-check"), {"items": items}, format="json").json()
    itself = owner.post(
        reverse("booking-check"),
        {
            "booking": own["id"],
            "items": [
                {
                    "service": salon.manicure.pk,
                    "staff_member": salon.ania.pk,
                    "starts_at": at(12).isoformat(),
                }
            ],
        },
        format="json",
    ).json()

    assert plan["conflicts"] == ["Ola Nowak ma już wizytę 10:00–11:00."]
    assert [warning["code"] for warning in plan["warnings"]] == ["not_assigned"]
    assert time(plan["items"][0]["ends_at"]) == at(11, 30)
    assert (itself["conflicts"], itself["warnings"]) == ([], [])
    assert itself["items"][0]["resource"] == salon.table_2.pk
    assert Booking.objects.count() == 2


def test_free_slots_skip_her_visits(owner, salon):
    url = reverse("booking-free-slots")
    params = {"staff_member": salon.ania.pk, "service": salon.manicure.pk, "date": MONDAY}
    before = [time(slot["starts_at"]) for slot in owner.get(url, params).json()]
    book(owner, salon)

    after = [time(slot["starts_at"]) for slot in owner.get(url, params).json()]

    assert (before[0], before[-1], len(before)) == (at(9), at(16), 85)
    assert at(10, 30) not in after
    assert len(after) == 85 - 23


def test_free_slots_of_a_moved_visit_count_its_own_time_as_free(owner, salon):
    url = reverse("booking-free-slots")
    params = {"staff_member": salon.ania.pk, "service": salon.manicure.pk, "date": MONDAY}
    moved = book(owner, salon).json()
    book(owner, salon, start=at(13))

    slots = [
        time(slot["starts_at"])
        for slot in owner.get(url, {**params, "booking": moved["id"]}).json()
    ]

    assert at(10, 30) in slots
    assert at(13) not in slots
    assert len(slots) == 85 - 23


def test_free_slots_do_not_take_a_visit_of_another_salon(owner, salon, tenant_b):
    client = Client.objects.create(tenant=tenant_b, first_name="Ewa", phone="600100999")
    foreign = Booking.objects.create(tenant=tenant_b, client=client)
    params = {
        "staff_member": salon.ania.pk,
        "service": salon.manicure.pk,
        "date": MONDAY,
        "booking": foreign.pk,
    }

    response = owner.get(reverse("booking-free-slots"), params)

    assert response.status_code == 400
    assert "booking" in response.json()
