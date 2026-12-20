"""Visits with several services (CAL-8, DECISIONS.md "Bookings")."""

# The messages use the en dash of time ranges, as the calendar shows them.
# ruff: noqa: RUF001
import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from bookings.models import Booking
from services.models import Service
from staff.models import StaffService

from .conftest import at

pytestmark = pytest.mark.django_db

LIST = "booking-list"
CHECK = "booking-check"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def both(salon):
    """Ania and Ola both do the pedicure too, so a visit has no warnings."""
    for person in (salon.ania, salon.ola):
        StaffService.objects.create(
            tenant=salon.tenant, staff_member=person, service=salon.pedicure
        )
    return salon


def item(service, person, start, minutes=None):
    body = {"service": service.pk, "staff_member": person.pk, "starts_at": start.isoformat()}
    if minutes:
        body["duration_minutes"] = minutes
    return body


def detail(booking_id):
    return reverse("booking-detail", kwargs={"pk": booking_id})


def services_in_order(booking_id):
    booking = Booking.objects.get(pk=booking_id)
    return [
        (row.position, row.service.name, row.starts_at)
        for row in booking.items.order_by("position")
    ]


def test_manicure_and_pedicure_by_two_people_make_one_visit(owner, both):
    salon = both
    response = owner.post(
        reverse(LIST),
        {
            "client": salon.zofia.pk,
            "items": [
                item(salon.manicure, salon.ania, at(10)),
                item(salon.pedicure, salon.ola, at(11)),
            ],
        },
        format="json",
    )

    assert response.status_code == 201, response.json()
    body = response.json()
    assert [(row["service"], row["staff_member"]) for row in body["items"]] == [
        (salon.manicure.pk, salon.ania.pk),
        (salon.pedicure.pk, salon.ola.pk),
    ]
    assert [row["price"] for row in body["items"]] == ["120.00", "150.00"]


def test_items_are_kept_in_the_order_of_their_starts(owner, both):
    salon = both
    response = owner.post(
        reverse(LIST),
        {
            "client": salon.zofia.pk,
            "items": [
                item(salon.pedicure, salon.ola, at(11)),
                item(salon.manicure, salon.ania, at(10)),
            ],
        },
        format="json",
    )

    assert response.status_code == 201, response.json()
    assert services_in_order(response.json()["id"]) == [
        (0, "Manicure hybrydowy", at(10)),
        (1, "Pedicure", at(11)),
    ]


def test_parallel_services_for_one_client_are_allowed(owner, both):
    salon = both
    response = owner.post(
        reverse(LIST),
        {
            "client": salon.zofia.pk,
            "items": [
                item(salon.manicure, salon.ania, at(10)),
                item(salon.pedicure, salon.ola, at(10)),
            ],
        },
        format="json",
    )

    assert response.status_code == 201, response.json()


def test_one_person_cannot_do_two_services_of_the_visit_at_once(owner, both):
    salon = both
    response = owner.post(
        reverse(LIST),
        {
            "client": salon.zofia.pk,
            "items": [
                item(salon.manicure, salon.ania, at(10)),
                item(salon.pedicure, salon.ania, at(10, 30)),
            ],
        },
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["items"] == ["Ania Kowal ma już wizytę 10:00–11:00."]


def test_swapping_two_services_of_one_person_keeps_each_price(owner, both):
    """The rows swap their times: each slot is free again only once both are written."""
    salon = both
    created = owner.post(
        reverse(LIST),
        {
            "client": salon.zofia.pk,
            "items": [
                item(salon.manicure, salon.ania, at(10)),
                item(salon.pedicure, salon.ania, at(11), 60),
            ],
        },
        format="json",
    ).json()
    Service.objects.filter(pk=salon.manicure.pk).update(price=Decimal("999"))

    response = owner.patch(
        detail(created["id"]),
        {
            "version": created["version"],
            "items": [
                item(salon.pedicure, salon.ania, at(10), 60),
                item(salon.manicure, salon.ania, at(11)),
            ],
        },
        format="json",
    )

    assert response.status_code == 200, response.json()
    assert [(row["service"], row["price"]) for row in response.json()["items"]] == [
        (salon.pedicure.pk, "150.00"),
        (salon.manicure.pk, "120.00"),
    ]
    assert services_in_order(created["id"]) == [
        (0, "Pedicure", at(10)),
        (1, "Manicure hybrydowy", at(11)),
    ]


def test_removing_a_service_removes_its_row(owner, both):
    salon = both
    created = owner.post(
        reverse(LIST),
        {
            "client": salon.zofia.pk,
            "items": [
                item(salon.manicure, salon.ania, at(10)),
                item(salon.pedicure, salon.ola, at(11)),
            ],
        },
        format="json",
    ).json()

    response = owner.patch(
        detail(created["id"]),
        {"version": created["version"], "items": [item(salon.pedicure, salon.ola, at(11))]},
        format="json",
    )

    assert response.status_code == 200, response.json()
    assert services_in_order(created["id"]) == [(0, "Pedicure", at(11))]


def test_a_taken_slot_of_another_visit_still_stops_the_change(owner, both):
    salon = both
    owner.post(
        reverse(LIST),
        {"client": salon.iwona.pk, "items": [item(salon.manicure, salon.ola, at(12))]},
        format="json",
    )
    created = owner.post(
        reverse(LIST),
        {"client": salon.zofia.pk, "items": [item(salon.manicure, salon.ania, at(10))]},
        format="json",
    ).json()

    response = owner.patch(
        detail(created["id"]),
        {"version": created["version"], "items": [item(salon.manicure, salon.ola, at(12))]},
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["items"] == ["Ola Nowak ma już wizytę 12:00–13:00."]


def test_the_check_says_which_service_each_problem_belongs_to(owner, both):
    salon = both
    owner.post(
        reverse(LIST),
        {"client": salon.iwona.pk, "items": [item(salon.pedicure, salon.ola, at(11))]},
        format="json",
    )

    response = owner.post(
        reverse(CHECK),
        {
            "items": [
                item(salon.consultation, salon.ania, at(9), 7),
                item(salon.manicure, salon.ania, at(16, 30)),
                item(salon.pedicure, salon.ola, at(11)),
            ]
        },
        format="json",
    )

    assert response.status_code == 200, response.json()
    plan = response.json()
    assert [planned["item"] for planned in plan["items"]] == [1, 2]
    assert plan["item_conflicts"] == [
        {"message": "Podaj czas w krokach co 5 minut, najwyżej 10 godzin.", "item": 0},
        {"message": "Ola Nowak ma już wizytę 11:00–12:30.", "item": 2},
    ]
    assert plan["conflicts"] == [problem["message"] for problem in plan["item_conflicts"]]
    assert [(warning["code"], warning["item"]) for warning in plan["warnings"]] == [
        ("outside_shift", 1)
    ]


def test_the_planned_items_keep_their_starts(owner, both):
    salon = both
    response = owner.post(
        reverse(CHECK),
        {
            "items": [
                item(salon.manicure, salon.ania, at(10)),
                item(salon.pedicure, salon.ola, at(11)),
            ]
        },
        format="json",
    )

    ends = [
        (planned["item"], dt.datetime.fromisoformat(planned["ends_at"]))
        for planned in response.json()["items"]
    ]
    assert ends == [(0, at(11)), (1, at(12, 30))]
