"""Who should be back and has nothing booked (RET-3)."""

import datetime as dt

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingStatus, ReturnDecision, WaitlistEntry, WaitlistStatus
from bookings.returns import due_clients
from clients.merge import merge_clients
from clients.models import Client, ClientConsent
from core.models import Perm, Role
from messaging.templates import messaging_settings
from sales.models import Package
from sales.tests.conftest import add_item, at, visit
from services.models import Service, ServiceCategory

pytestmark = pytest.mark.django_db

TODAY = dt.date(2027, 3, 15)
RETURNS = "returns"


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    now = at(9, date=TODAY).astimezone(dt.UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def brows(salon) -> Service:
    category = ServiceCategory.objects.create(tenant=salon.tenant, name="Brwi")
    return Service.objects.create(
        tenant=salon.tenant, category=category, name="Henna", duration_minutes=30, price=60
    )


@pytest.fixture(autouse=True)
def _interval(salon):
    interval(salon.manicure, 3)


def interval(service, weeks):
    service.return_weeks = weeks
    service.save()


def done(salon, days_ago, hour=10, **fields):
    """A completed visit so many days ago."""
    day = TODAY - dt.timedelta(days=days_ago)
    return visit(salon, start=at(hour, date=day), status=BookingStatus.COMPLETED, **fields)


def listed(client, **query):
    response = client.get(reverse(RETURNS), query)
    assert response.status_code == 200, response.json()
    return response.json()


def due(salon) -> list[tuple[int, list[str]]]:
    return [
        (found.client.pk, [service.item.service.name for service in found.services])
        for found in due_clients(salon.tenant)
    ]


def hide(client, person, **fields):
    data = {"client": person.pk, **fields}
    return client.post(reverse("return-decision-list"), data, format="json")


# --- Who is due ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("days_ago", "expected"),
    [(13, False), (14, True), (21, True), (21 + 56, True), (21 + 57, False)],
)
def test_a_client_is_due_from_a_week_before_until_8_weeks_after(salon, days_ago, expected):
    done(salon, days_ago)

    assert bool(due(salon)) is expected


def test_the_days_before_are_a_setting(salon):
    done(salon, 0)
    settings = messaging_settings(salon.tenant)
    settings.return_lead_days = 21
    settings.save()

    assert due(salon) == [(salon.zofia.pk, ["Manicure hybrydowy"])]


def test_a_later_visit_in_the_category_replaces_the_earlier_one(salon, brows):
    done(salon, 30)
    done(salon, 10, service=brows)
    assert len(due(salon)) == 1

    # Pedicure is in the same category and has no interval.
    later = done(salon, 5, service=salon.pedicure)
    assert due(salon) == []

    later.status = BookingStatus.CONFIRMED
    later.save()
    assert len(due(salon)) == 1


def test_services_of_one_visit_do_not_replace_each_other(salon):
    booking = done(salon, 20)
    day = TODAY - dt.timedelta(days=20)
    add_item(salon, booking, salon.consultation, salon.ania, at(12, date=day), "0")
    assert due(salon) == [(salon.zofia.pk, ["Manicure hybrydowy"])]

    interval(salon.pedicure, 2)
    add_item(salon, booking, salon.pedicure, salon.ania, at(11, date=day), "150")
    [found] = due_clients(salon.tenant)
    assert [(s.item.service, s.day) for s in found.services] == [
        (salon.pedicure, day + dt.timedelta(weeks=2))
    ]


def test_one_row_per_client_with_the_earliest_date_first(salon, brows):
    interval(brows, 4)
    done(salon, 20)
    done(salon, 30, service=brows)
    done(salon, 25, client=salon.iwona)

    assert due(salon) == [
        (salon.iwona.pk, ["Manicure hybrydowy"]),
        (salon.zofia.pk, ["Henna", "Manicure hybrydowy"]),
    ]


def test_only_completed_visits_count(salon):
    for status in (BookingStatus.CANCELLED_CLIENT, BookingStatus.NO_SHOW, BookingStatus.DELETED):
        visit(salon, start=at(10, date=TODAY - dt.timedelta(days=20)), status=status)

    assert due(salon) == []


@pytest.mark.parametrize("status", [BookingStatus.SCHEDULED, BookingStatus.CONFIRMED])
def test_a_client_with_any_visit_ahead_is_left_out(salon, brows, status):
    done(salon, 20)
    booked = visit(
        salon, start=at(9, date=TODAY + dt.timedelta(days=90)), service=brows, status=status
    )
    assert due(salon) == []

    booked.status = BookingStatus.CANCELLED_CLIENT
    booked.save()
    assert len(due(salon)) == 1


def test_a_client_who_is_here_today_is_left_out(salon):
    done(salon, 20)
    visit(salon, start=at(8), status=BookingStatus.CONFIRMED)

    assert due(salon) == []


def test_a_client_on_the_waitlist_is_left_out(salon):
    done(salon, 20)
    entry = WaitlistEntry.objects.create(
        tenant=salon.tenant,
        client=salon.zofia,
        service=salon.pedicure,
        date_from=TODAY,
        date_to=TODAY,
    )
    assert due(salon) == []

    entry.status = WaitlistStatus.CLOSED
    entry.save()
    assert len(due(salon)) == 1


def test_archived_and_merged_clients_are_left_out(salon):
    done(salon, 30)
    done(salon, 20, client=salon.iwona)

    merge_clients(salon.zofia, salon.iwona, {})
    # One person now, and only her later manicure counts.
    [found] = due_clients(salon.tenant)
    assert (found.client, found.day) == (salon.zofia, TODAY + dt.timedelta(days=1))

    salon.zofia.refresh_from_db()
    salon.zofia.is_archived = True
    salon.zofia.save()
    assert due(salon) == []


def test_voiding_the_checkout_takes_the_client_off_the_list(owner, salon):
    booking = visit(salon, start=at(10, date=TODAY - dt.timedelta(days=20)))
    item = booking.items.get()
    response = owner.post(
        reverse("sale-list"),
        {
            "booking": booking.pk,
            "version": booking.version,
            "items": [{"kind": "service", "booking_item": item.pk, "unit_price": "120.00"}],
            "payments": [{"method": "card", "amount": "120.00"}],
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    assert len(due(salon)) == 1

    voided = owner.post(
        reverse("sale-void", args=[response.json()["id"]]), {"reason": "Pomyłka"}, format="json"
    )
    assert voided.status_code == 200, voided.json()
    assert due(salon) == []


# --- Hiding -------------------------------------------------------------------------------------


def test_a_skipped_client_is_back_after_her_next_completed_visit(owner, salon, brows):
    done(salon, 20)
    response = hide(owner, salon.zofia, reason="Wyprowadziła się")

    assert response.status_code == 201, response.json()
    decision = ReturnDecision.objects.get()
    assert (decision.hidden_until, decision.reason) == (None, "Wyprowadziła się")
    assert decision.created_by == owner.user
    assert due(salon) == []

    done(salon, 1, service=brows)
    assert len(due(salon)) == 1


def test_a_client_is_hidden_with_all_her_services(owner, salon, brows):
    interval(brows, 3)
    done(salon, 20)
    done(salon, 18, service=brows)
    hide(owner, salon.zofia)

    assert due(salon) == []


def test_a_postponed_client_is_back_after_7_days(owner, salon, monkeypatch):
    done(salon, 20)
    body = hide(owner, salon.zofia, postpone=True).json()
    assert body["hidden_until"] == "2027-03-22"

    for days, expected in ((6, 0), (7, 1)):
        later = at(9, date=TODAY + dt.timedelta(days=days))
        assert len(due_clients(salon.tenant, later)) == expected


def test_hiding_can_be_undone_and_replaced(owner, salon):
    done(salon, 20)
    first = hide(owner, salon.zofia, postpone=True).json()
    second = hide(owner, salon.zofia).json()
    assert ReturnDecision.objects.get(is_active=True).pk == second["id"]

    undone = owner.post(reverse("return-decision-undo", args=[second["id"]]))

    assert (undone.status_code, undone.json()["is_active"]) == (200, False)
    assert len(due(salon)) == 1
    assert owner.post(reverse("return-decision-undo", args=[first["id"]])).status_code == 200


def test_a_client_without_a_completed_visit_cannot_be_hidden(owner, salon):
    response = hide(owner, salon.zofia)

    assert (response.status_code, response.json()) == (
        400,
        {"client": ["Ta klientka nie ma zakończonej wizyty."]},
    )


# --- The API ------------------------------------------------------------------------------------


def test_the_filters_and_their_counts(owner, salon):
    people = [salon.zofia, salon.iwona] + [
        Client.objects.create(tenant=salon.tenant, first_name=f"Klientka {n}") for n in range(2)
    ]
    # Due in 7 days, today, yesterday and 20 days ago.
    for person, days_ago in zip(people, (14, 21, 22, 41), strict=True):
        staff = salon.ola if person == salon.iwona else salon.ania
        done(salon, days_ago, client=person, person=staff)

    body = listed(owner)
    assert (body["count"], body["counts"]) == (4, {"all": 4, "week": 2, "overdue": 2})
    assert [row["client"]["id"] for row in body["results"]] == [p.pk for p in reversed(people)]

    week = listed(owner, state="week")
    assert [row["client"]["id"] for row in week["results"]] == [salon.iwona.pk, salon.zofia.pk]
    olas = listed(owner, state="overdue", staff_member=salon.ola.pk)
    assert (olas["count"], olas["counts"]) == (0, {"all": 1, "week": 1, "overdue": 0})
    # The last page when the asked one is gone.
    assert listed(owner, page=5)["page"] == 1


def test_a_row_has_the_visit_the_karnet_and_the_sms(owner, salon):
    booking = done(salon, 20)
    karnet = Package.objects.create(
        tenant=salon.tenant,
        client=salon.zofia,
        name="Manicure, 6 zabiegów",
        treatments=6,
        price=600,
        valid_until=TODAY,
    )
    karnet.services.add(salon.manicure)

    [row] = listed(owner)["results"]

    assert (row["client"]["first_name"], row["day"]) == ("Zofia", "2027-03-16")
    assert row["services"] == [
        {
            "service": salon.manicure.pk,
            "service_name": "Manicure hybrydowy",
            "staff_member": salon.ania.pk,
            "booking": booking.pk,
            "visit_day": "2027-02-23",
            "day": "2027-03-16",
            "package": {"name": "Manicure, 6 zabiegów", "treatments": 6, "left": 6},
        }
    ]
    assert row["sms"] == {"state": "no_consent", "at": None}

    ClientConsent.objects.create(
        tenant=salon.tenant,
        client=salon.zofia,
        channel="sms",
        purpose="marketing",
        granted=True,
        source="reception",
    )
    assert listed(owner)["results"][0]["sms"]["state"] == "no_phone"
    Client.objects.filter(pk=salon.zofia.pk).update(phone="601234567")
    assert listed(owner)["results"][0]["sms"]["state"] == "available"


def test_the_list_costs_no_query_per_client(owner, salon):
    def queries() -> int:
        with CaptureQueriesContext(connection) as captured:
            listed(owner)
        return len(captured)

    done(salon, 20)
    listed(owner)  # The first request creates the salon's message settings.
    one = queries()
    for number in range(4):
        client = Client.objects.create(tenant=salon.tenant, first_name=f"Klientka {number}")
        done(salon, 20, hour=11 + number, client=client)
    assert queries() == one


def test_the_list_needs_manage_all_bookings(api_client_for, tenant_a, salon):
    done(salon, 20)
    allowed = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_ALL_BOOKINGS])
    refused = api_client_for(
        tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_OWN_BOOKINGS, Perm.MANAGE_CLIENTS]
    )

    assert refused.get(reverse(RETURNS)).status_code == 403
    assert hide(refused, salon.zofia).status_code == 403
    assert len(listed(allowed)["results"]) == 1
    decision = hide(allowed, salon.zofia).json()
    undo = reverse("return-decision-undo", args=[decision["id"]])
    assert refused.post(undo).status_code == 403
    assert allowed.post(undo).status_code == 200


def test_another_salon_sees_and_hides_nobody_here(api_client_for, tenant_b, salon):
    done(salon, 20)
    stranger = api_client_for(tenant_b)

    assert listed(stranger)["results"] == []
    assert hide(stranger, salon.zofia).status_code == 400
    assert stranger.get(reverse(RETURNS), {"staff_member": salon.ania.pk}).status_code == 400
    assert ReturnDecision.objects.count() == 0
