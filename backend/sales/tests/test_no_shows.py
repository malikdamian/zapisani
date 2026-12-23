"""A no-show that takes a treatment from a karnet, and undoing it (PKG-5)."""

import datetime as dt
import threading
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from bookings.models import BookingStatus
from bookings.visits import change_status
from core.models import Membership, Perm, Role
from finance.models import Revenue
from sales.models import PackageUse, Sale
from sales.packages import package_state

from .conftest import PAST_MONDAY, add_item, at, visit
from .test_packages import make_package

pytestmark = pytest.mark.django_db


def set_status(api, booking, status="no_show", items=(), **fields):
    booking.refresh_from_db()
    body = {"version": booking.version, "status": status, "package_items": list(items)} | fields
    url = reverse("booking-set-status", kwargs={"pk": booking.pk})
    return api.post(url, body, format="json")


def ids(booking) -> list[int]:
    return [item.pk for item in booking.items.all()]


def left(package) -> int:
    package.refresh_from_db()
    return package_state(package, dt.date.min).left


def details(api, package):
    return api.get(reverse("package-detail", kwargs={"pk": package.pk})).json()


def test_a_no_show_takes_nothing_by_itself(owner, salon):
    package = make_package(salon)

    response = set_status(owner, visit(salon))

    assert (response.status_code, response.json()["no_show_packages"]) == (200, [])
    assert left(package) == 6


def test_a_no_show_can_take_a_treatment(owner, salon):
    package = make_package(salon)
    booking = visit(salon, start=at(9, date=PAST_MONDAY))

    response = set_status(owner, booking, items=ids(booking))

    assert response.status_code == 200
    assert response.json()["status"] == "no_show"
    assert response.json()["no_show_packages"] == [
        {"name": package.name, "treatments": 6, "left": 5}
    ]
    [use] = details(owner, package)["uses"]
    assert (use["kind"], use["number"], use["date"]) == ("no_show", 1, PAST_MONDAY.isoformat())
    assert (use["value"], use["service_name"]) == ("100.00", salon.manicure.name)
    # Nobody did the treatment, so nobody earns from it.
    assert (use["staff_member"], use["created_by_name"]) == (None, owner.user.email)
    assert not Sale.objects.exists()
    assert not Revenue.objects.exists()


def test_only_the_chosen_services_take_a_treatment(owner, salon):
    package = make_package(salon, treatments=1, price=Decimal(100))
    booking = visit(salon)
    second = add_item(salon, booking, salon.manicure, salon.ania, at(11), "120")

    # The karnet has one treatment, and the first service does not reserve it.
    assert set_status(owner, booking, items=[second.pk]).status_code == 200

    assert left(package) == 0
    assert PackageUse.objects.get().booking_item == second


def test_undoing_the_no_show_gives_the_treatment_back(owner, salon):
    package = make_package(salon)
    booking = visit(salon)
    set_status(owner, booking, items=ids(booking))

    response = set_status(owner, booking, "scheduled")

    assert (response.status_code, response.json()["no_show_packages"]) == (200, [])
    assert left(package) == 6
    assert details(owner, package)["uses"] == []
    # It can be taken again.
    assert set_status(owner, booking, items=ids(booking)).status_code == 200
    assert left(package) == 5


def test_a_no_show_of_an_ended_karnet_stays(owner, salon):
    package = make_package(salon)
    booking = visit(salon)
    set_status(owner, booking, items=ids(booking))
    package.ended_at = timezone.now()
    package.save()

    response = set_status(owner, booking, "scheduled")

    assert response.status_code == 400
    assert "status" in response.json()
    booking.refresh_from_db()
    assert booking.status == BookingStatus.NO_SHOW
    assert not PackageUse.objects.get().is_cancelled


def test_nothing_changes_when_no_karnet_fits(owner, salon):
    make_package(salon, client=salon.iwona)
    make_package(salon, valid_until=PAST_MONDAY - dt.timedelta(days=1))
    booking = visit(salon, start=at(9, date=PAST_MONDAY))

    response = set_status(owner, booking, items=ids(booking))

    assert response.status_code == 400
    assert "package_items" in response.json()
    booking.refresh_from_db()
    assert booking.status == BookingStatus.CONFIRMED
    assert not PackageUse.objects.exists()


def test_services_of_another_visit_are_refused(owner, salon):
    make_package(salon)
    other = visit(salon, person=salon.ola)

    response = set_status(owner, visit(salon), items=ids(other))

    assert response.status_code == 400
    assert "package_items" in response.json()


def test_only_a_no_show_takes_a_treatment(owner, salon):
    package = make_package(salon)
    booking = visit(salon)

    response = set_status(
        owner, booking, "cancelled_client", items=ids(booking), cancel_reason="client"
    )

    assert response.status_code == 400
    assert "package_items" in response.json()
    assert left(package) == 6


def test_without_close_visits_karnety_are_hidden(owner, api_client_for, tenant_a, salon):
    package = make_package(salon)
    booking = visit(salon)
    books = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_ALL_BOOKINGS])

    assert set_status(books, booking, items=ids(booking)).status_code == 403
    assert left(package) == 6

    set_status(owner, booking, items=ids(booking))
    seen = books.get(reverse("booking-detail", kwargs={"pk": booking.pk})).json()
    assert (seen["status"], seen["no_show_packages"]) == ("no_show", [])


def test_the_calendar_costs_no_query_per_no_show(owner, salon, django_assert_num_queries):
    make_package(salon)
    first = visit(salon)
    set_status(owner, first, items=ids(first))
    url = reverse("booking-list")
    with CaptureQueriesContext(connection) as one:
        owner.get(url)
    # Counted now: the next requests clear the log.
    queries = len(one)
    for hour in (12, 14):
        booking = visit(salon, start=at(hour))
        set_status(owner, booking, items=ids(booking))

    with django_assert_num_queries(queries):
        assert len(owner.get(url).json()["results"]) == 3


@pytest.mark.django_db(transaction=True)
def test_two_no_shows_at_once_cannot_take_the_last_treatment(salon, make_member):
    membership = Membership.objects.get(user=make_member(salon.tenant))
    package = make_package(salon, treatments=1, price=Decimal(100))
    bookings = [visit(salon), visit(salon, person=salon.ola)]
    start = threading.Barrier(2)
    results: list[str] = []

    def mark(booking):
        try:
            start.wait()
            change_status(
                membership, booking, booking.version, "no_show", package_items=ids(booking)
            )
            results.append("saved")
        except ValidationError:
            results.append("refused")
        except Exception as error:
            results.append(repr(error))
        finally:
            connection.close()

    threads = [threading.Thread(target=mark, args=(booking,)) for booking in bookings]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["refused", "saved"]
    assert left(package) == 0
