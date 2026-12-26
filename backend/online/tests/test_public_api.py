"""What the public page reads without a login (ONL-5). MONDAY is 15 March 2027, 9-17."""

import datetime as dt

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from bookings.models import Booking, BookingItem
from bookings.tests.conftest import MONDAY, WARSAW, at
from core.models import Role
from finance.attachments import PNG
from messaging.templates import messaging_settings
from online.models import OnlineBookingSettings
from online.public_api import web_link
from services.models import ServiceCategory
from staff.models import StaffMember, StaffService

pytestmark = pytest.mark.django_db

PNG_FILE = b"\x89PNG\r\n\x1a\n" + b"0" * 32
DAY = dt.timedelta(days=1)


def url(name: str, salon: str = "salon-a") -> str:
    return reverse(f"online-{name}", kwargs={"salon": salon})


def info():
    response = APIClient().get(url("salon"))
    assert response.status_code == 200
    return response.json()


def times(**query):
    return APIClient().get(url("times"), query)


def hours(day):
    return [
        dt.datetime.fromisoformat(start).astimezone(WARSAW).strftime("%H:%M")
        for start in day["times"]
    ]


def book(salon, person, start, end) -> None:
    booking = Booking.objects.create(tenant=salon.tenant, client=salon.iwona)
    BookingItem.objects.create(
        tenant=salon.tenant,
        booking=booking,
        service=salon.manicure,
        staff_member=person,
        starts_at=start,
        ends_at=end,
        duration_minutes=int((end - start).total_seconds() // 60),
        price=100,
    )


# The salon


def test_the_page_shows_exactly_these_fields(page):
    contact = messaging_settings(page.tenant)
    contact.salon_address = "ul. Prosta 1, Warszawa"
    contact.salon_phone = "221234567"
    contact.review_link = "g.page/r/abc/review"
    contact.save()
    category = page.manicure.category_id

    data = info()

    # A new field for clients has to be added here on purpose.
    assert data.pop("opening_hours")[0] == {
        "weekday": 0,
        "opens_at": "08:00:00",
        "closes_at": "19:00:00",
    }
    assert data == {
        "name": "Salon A",
        "address": "ul. Prosta 1, Warszawa",
        "phone": "221234567",
        "review_link": "https://g.page/r/abc/review",
        "color": "#96475A",
        "logo_version": "",
        "welcome_text": "",
        "terms": "Regulamin",
        "privacy_notice": "Dane",
        "cancel_limit_hours": 24,
        "turnstile_site_key": "1x00000000000000000000AA",
        "categories": [
            {
                "id": category,
                "name": "Manicure",
                "services": [
                    {
                        "id": page.manicure.pk,
                        "name": "Manicure hybrydowy",
                        "duration_minutes": 60,
                        "price": "120.00",
                        "price_max": None,
                        "people": [page.ania.pk, page.ola.pk],
                    },
                    {
                        "id": page.pedicure.pk,
                        "name": "Pedicure",
                        "duration_minutes": 90,
                        "price": "150.00",
                        "price_max": None,
                        "people": [page.ania.pk],
                    },
                ],
            }
        ],
        "people": [
            {"id": page.ania.pk, "name": "Ania", "photo_version": ""},
            {"id": page.ola.pk, "name": "Ola", "photo_version": ""},
        ],
    }


def test_closed_days_are_left_out_of_the_opening_hours(page):
    assert [day["weekday"] for day in info()["opening_hours"]] == [0, 1, 2, 3, 4, 5]


def test_two_people_with_one_first_name_get_an_initial(page):
    page.ola.first_name = "Ania"
    page.ola.save()

    assert [person["name"] for person in info()["people"]] == ["Ania K.", "Ania N."]


@pytest.mark.parametrize(
    ("link", "shown"),
    [
        ("", ""),
        ("https://g.page/r/abc", "https://g.page/r/abc"),
        ("HTTP://g.page", "HTTP://g.page"),
        (" g.page/r/abc ", "https://g.page/r/abc"),
        ("javascript:alert(1)", ""),
        ("data:text/html,x", ""),
    ],
)
def test_the_review_link_is_always_a_web_address(link, shown):
    assert web_link(link) == shown


def hide_service_offline(page):
    page.manicure.is_online_bookable = False
    page.manicure.save()


def hide_service_archived(page):
    page.manicure.is_archived = True
    page.manicure.save()


def hide_service_category(page):
    archived = ServiceCategory.objects.create(tenant=page.tenant, name="Stare", is_archived=True)
    page.manicure.category = archived
    page.manicure.save()


def hide_service_without_length(page):
    page.manicure.duration_minutes = None
    page.manicure.save()


@pytest.mark.parametrize(
    "hide",
    [
        hide_service_offline,
        hide_service_archived,
        hide_service_category,
        hide_service_without_length,
    ],
)
def test_a_service_that_is_off_is_not_shown_and_cannot_be_asked_for(page, hide):
    hide(page)

    data = info()

    names = [service["name"] for group in data["categories"] for service in group["services"]]
    assert names == ["Pedicure"]
    # Ola does nothing else online.
    assert [person["name"] for person in data["people"]] == ["Ania"]
    response = times(services=page.manicure.pk)
    assert response.status_code == 400
    assert response.json() == {"services": ["Wybierz usługi jeszcze raz."]}


@pytest.mark.parametrize("field", ["is_active", "takes_bookings", "bookable_online"])
def test_a_person_who_is_off_is_not_shown_and_cannot_be_asked_for(page, field):
    setattr(page.ania, field, False)
    page.ania.save()

    data = info()

    assert [person["name"] for person in data["people"]] == ["Ola"]
    # Only Ania does a pedicure.
    services = [service for group in data["categories"] for service in group["services"]]
    assert [(service["name"], service["people"]) for service in services] == [
        ("Manicure hybrydowy", [page.ola.pk])
    ]
    response = times(services=page.manicure.pk, person=page.ania.pk)
    assert response.status_code == 400
    assert response.json() == {"person": ["Wybierz inną osobę."]}


def test_another_business_is_never_shown_and_cannot_be_asked_for(page, tenant_b):
    category = ServiceCategory.objects.create(tenant=tenant_b, name="Brwi")
    foreign = category.services.create(
        tenant=tenant_b, name="Henna", duration_minutes=30, price=50, is_online_bookable=True
    )
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Ewa", bookable_online=True)
    StaffService.objects.create(tenant=tenant_b, staff_member=stranger, service=foreign)

    assert "Henna" not in str(info())
    assert "Ewa" not in str(info())
    assert times(services=foreign.pk).status_code == 400
    assert times(services=page.manicure.pk, person=stranger.pk).status_code == 400


# Which salon


@pytest.mark.parametrize("name", ["salon", "logo", "times"])
def test_an_unknown_an_inactive_and_a_switched_off_salon_look_the_same(page, tenant_b, name):
    OnlineBookingSettings.objects.create(tenant=tenant_b, is_enabled=True)
    tenant_b.is_active = False
    tenant_b.save()
    page.online.is_enabled = False
    page.online.save()

    answers = [APIClient().get(url(name, slug)) for slug in ("nobody", "salon-b", "salon-a")]

    assert [answer.status_code for answer in answers] == [404, 404, 404]
    assert len({answer.content for answer in answers}) == 1


def test_a_staff_login_changes_nothing(page, api_client_for, tenant_b):
    stranger = api_client_for(tenant_b, role=Role.OWNER)
    colleague = api_client_for(page.tenant, role=Role.OWNER)

    answers = [client.get(url("salon")).json() for client in (stranger, colleague)]

    assert answers == [info(), info()]


@pytest.mark.parametrize("name", ["salon", "logo", "times"])
@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_nothing_can_be_changed(page, name, method):
    assert getattr(APIClient(), method)(url(name)).status_code == 405


# The logo


def test_only_the_logo_can_be_downloaded(page, api_client_for):
    assert APIClient().get(url("logo")).status_code == 404

    page.online.logo_type = PNG.content_type
    page.online.logo.save("tajne imię.png", ContentFile(PNG_FILE))
    response = APIClient().get(url("logo"))

    assert b"".join(response) == PNG_FILE
    assert response["Content-Type"] == "image/png"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "tajne" not in response["Content-Disposition"]
    assert info()["logo_version"]


# Photos of the staff


def photo_url(person, salon: str = "salon-a") -> str:
    return reverse("online-photo", kwargs={"salon": salon, "person": person.pk})


def photo_status(person, salon: str = "salon-a") -> int:
    return APIClient().get(photo_url(person, salon)).status_code


@pytest.fixture
def photo(page):
    page.ania.photo.save("tajne imię.jpg", ContentFile(b"jpeg"))
    return page.ania


def test_the_page_shows_the_photo_of_a_person(page, photo):
    response = APIClient().get(photo_url(photo))

    assert b"".join(response) == b"jpeg"
    assert response["Content-Type"] == "image/jpeg"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "public" not in response["Cache-Control"]
    assert "tajne" not in response["Content-Disposition"]
    people = {person["name"]: person["photo_version"] for person in info()["people"]}
    assert people == {"Ania": photo.photo_version, "Ola": ""}
    assert photo_status(page.ola) == 404


@pytest.mark.parametrize(
    "change",
    [{"photo": ""}, {"bookable_online": False}, {"takes_bookings": False}, {"is_active": False}],
    ids=["removed", "not online", "takes no bookings", "inactive"],
)
def test_the_address_of_a_photo_closes_with_the_person(page, photo, change):
    assert photo_status(photo) == 200

    for field, value in change.items():
        setattr(photo, field, value)
    photo.save()

    assert photo_status(photo) == 404
    assert not any(person["photo_version"] for person in info()["people"])


def test_a_photo_opens_only_on_the_page_of_its_salon(page, photo, tenant_b):
    OnlineBookingSettings.objects.create(tenant=tenant_b, is_enabled=True)
    assert photo_status(photo, "salon-b") == 404

    page.online.is_enabled = False
    page.online.save()
    assert photo_status(photo) == 404


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_a_photo_cannot_be_changed_on_the_page(photo, method):
    assert getattr(APIClient(), method)(photo_url(photo)).status_code == 405


# Free hours


def test_free_hours_have_exactly_these_fields(page):
    data = times(services=page.manicure.pk, days=2).json()

    assert set(data) == {"first_date", "last_date", "days", "people"}
    assert (data["first_date"], data["last_date"]) == ("2027-03-15", "2027-05-14")
    assert [set(day) for day in data["days"]] == [{"date", "times"}] * 2
    assert data["people"] == [
        {"id": page.ania.pk, "first_day": "2027-03-15"},
        {"id": page.ola.pk, "first_day": "2027-03-15"},
    ]


def test_hours_start_every_quarter_after_the_shortest_notice(page):
    # It is 8:00 and the notice is 3 hours; a manicure takes an hour and the shift ends at 17.
    day = times(services=page.manicure.pk, person=page.ania.pk, days=1).json()["days"][0]

    assert (hours(day)[:3], hours(day)[-1]) == (["11:00", "11:15", "11:30"], "16:00")


def test_anyone_joins_the_hours_of_all_the_people(page):
    book(page, page.ania, at(9), at(17))
    book(page, page.ola, at(9), at(15))

    data = times(services=page.manicure.pk, days=1).json()

    assert hours(data["days"][0]) == ["15:00", "15:15", "15:30", "15:45", "16:00"]
    assert data["people"] == [
        {"id": page.ania.pk, "first_day": None},
        {"id": page.ola.pk, "first_day": "2027-03-15"},
    ]


def test_the_first_free_day_may_be_after_the_days_asked_for(page):
    page.shift(page.ania, date=MONDAY + 21 * DAY)
    book(page, page.ania, at(9), at(17))

    data = times(services=page.manicure.pk, days=7).json()

    assert data["people"][0] == {"id": page.ania.pk, "first_day": "2027-04-05"}


def test_several_services_are_one_block_done_by_one_person(page):
    book(page, page.ania, at(13, 30), at(17))

    data = times(services=[page.manicure.pk, page.pedicure.pk], days=1).json()

    # 60 + 90 minutes, and only Ania does both.
    assert hours(data["days"][0]) == ["11:00"]
    assert [person["id"] for person in data["people"]] == [page.ania.pk]


def test_only_the_days_that_can_be_booked_are_answered(page):
    page.online.max_days_ahead = 3
    page.online.save()

    def dates(**query):
        return [day["date"] for day in times(services=page.manicure.pk, **query).json()["days"]]

    everything = ["2027-03-15", "2027-03-16", "2027-03-17", "2027-03-18"]
    assert dates(days=14) == everything
    assert dates(days=14, date="1900-01-01") == everything
    assert dates(date="2027-03-17") == everything[2:]
    assert dates(date="9999-12-31") == everything[3:]


def test_a_notice_longer_than_the_days_ahead_leaves_no_hours(page):
    page.online.min_notice_hours = 168
    page.online.max_days_ahead = 1
    page.online.save()
    page.shift(page.ania, date=MONDAY + DAY)

    data = times(services=page.manicure.pk).json()

    assert [(day["date"], day["times"]) for day in data["days"]] == [("2027-03-16", [])]


@pytest.mark.parametrize(
    "query",
    [
        {},
        {"services": "x"},
        {"services": 10**30},
        {"services": list(range(1, 12))},
        {"days": 15},
        {"days": 0},
        {"date": "2027-02-30"},
        {"person": "x"},
        {"person": 10**30},
    ],
)
def test_wrong_questions_are_refused(page, query):
    if query and "services" not in query:
        query = {"services": page.manicure.pk, **query}

    assert times(**query).status_code == 400


def test_the_same_service_twice_is_refused(page):
    assert times(services=[page.manicure.pk, page.manicure.pk]).status_code == 400


def test_the_number_of_queries_does_not_grow_with_people_and_days(page):
    # The first read creates the default opening hours.
    times(services=page.manicure.pk)

    def queries(**query) -> int:
        with CaptureQueriesContext(connection) as captured:
            assert times(services=page.manicure.pk, **query).status_code == 200
        return len(captured)

    assert queries(days=14) == queries(days=1, person=page.ania.pk)


def test_the_answer_with_hours_is_never_stored(page):
    assert times(services=page.manicure.pk)["Cache-Control"] == "no-store"


# The limit of requests


def test_requests_are_limited_per_address(page, monkeypatch):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "online_page", "2/min")
    first, second = APIClient(REMOTE_ADDR="10.0.0.1"), APIClient(REMOTE_ADDR="10.0.0.2")

    # Guessing the names of salons counts too, and so does a made-up address in the header.
    codes = [
        first.get(url("salon", "nobody"), HTTP_X_FORWARDED_FOR=f"8.8.8.{number}").status_code
        for number in range(3)
    ]

    assert codes == [404, 404, 429]
    assert second.get(url("salon")).status_code == 200
