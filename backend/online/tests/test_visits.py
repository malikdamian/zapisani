"""Booking online, "Twoje wizyty" and the link to a visit (ONL-7, ADR 016 and 017)."""

import datetime as dt
import re
import threading
import uuid
from typing import Any

import pytest
from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from bookings.models import Booking, BookingSource, BookingStatus
from bookings.tests.conftest import MONDAY, at
from clients.models import Client, ClientConsent, ConsentChannel, ConsentPurpose
from messaging import providers
from messaging.models import Channel, Message, MessageKind, MessageStatus, MessagingSettings
from messaging.outbox import create_due_reminders, run_outbox
from messaging.providers import FakeSmsProvider, SmsError
from messaging.templates import template_for
from online.links import visit_key, visit_link
from online.models import OnlineBookingSettings, OnlineRequest, PhoneCheck, RememberedPhone
from online.phone_checks import remember
from online.tasks import delete_old_phone_checks
from scheduling.opening import opening_hours
from services.models import ServiceCategory
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

PHONE = "+48601234567"
NEXT_WEEK = MONDAY + dt.timedelta(days=7)
LATER = MONDAY + dt.timedelta(days=21)


def url(name: str, salon: str = "salon-a") -> str:
    return reverse(f"online-{name}", kwargs={"salon": salon})


@pytest.fixture(autouse=True)
def sent():
    providers.outbox.clear()
    yield providers.outbox
    providers.outbox.clear()


@pytest.fixture
def shop(page):
    """The open page, with people at work for three Mondays and what the confirmation needs."""
    for date in (NEXT_WEEK, LATER):
        page.shift(page.ania, date)
        page.shift(page.ola, date)
    MessagingSettings.objects.create(
        tenant=page.tenant, salon_phone="512 000 111", salon_address="Polna 1, Warszawa"
    )
    return page


def browser_of(tenant, phone=PHONE) -> APIClient:
    """A browser that has proved this phone."""
    now = timezone.now()
    check = PhoneCheck.objects.create(tenant=tenant, phone=phone, code_hash="", expires_at=now)
    response = HttpResponse()
    remember(RequestFactory().get("/"), response, check, for_long=True)
    client = APIClient()
    client.cookies.update(response.cookies)
    return client


@pytest.fixture
def browser(shop):
    return browser_of(shop.tenant)


@pytest.fixture
def book(shop, browser, django_capture_on_commit_callbacks):
    def book(client=None, **changes):
        data = {
            "request_key": str(uuid.uuid4()),
            "services": [shop.manicure.pk],
            "starts_at": at(12, date=NEXT_WEEK).isoformat(),
            "first_name": "Natalia",
            "last_name": "Sowa",
        } | changes
        with django_capture_on_commit_callbacks(execute=True):
            return (client or browser).post(url("bookings"), data, format="json")

    return book


def staff_visit(salon, person, start, service=None, client=None, source=BookingSource.STAFF):
    service = service or salon.manicure
    booking = Booking.objects.create(
        tenant=person.tenant, client=client or salon.iwona, source=source
    )
    booking.items.create(
        tenant=person.tenant,
        service=service,
        staff_member=person,
        starts_at=start,
        ends_at=start + dt.timedelta(minutes=service.duration_minutes),
        duration_minutes=service.duration_minutes,
        price=service.price,
    )
    return booking


# The whole path, as the page sends it


def test_the_first_visit_needs_a_code_and_the_second_does_not(
    shop, sent, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setattr("online.turnstile.is_person", lambda token, ip: token == "person")
    phone = APIClient(enforce_csrf_checks=True)

    def post(address: str, data: dict[str, Any]) -> Any:
        token = phone.cookies["csrftoken"].value
        with django_capture_on_commit_callbacks(execute=True):
            return phone.post(address, data, format="json", headers={"X-CSRFToken": token})

    def book_first_hour(service, person, date, **name) -> Any:
        query = {"services": service.pk, "person": person.pk, "date": date.isoformat(), "days": 1}
        hours = phone.get(url("times"), query).json()["days"][0]["times"]
        visit = {"services": [service.pk], "person": person.pk, "starts_at": hours[0]}
        return post(url("bookings"), {"request_key": str(uuid.uuid4()), **visit, **name})

    assert phone.get(url("me")).json()["phone"] == ""
    natalia = {"first_name": "Natalia", "last_name": "Sowa"}
    assert book_first_hour(shop.manicure, shop.ania, NEXT_WEEK, **natalia).status_code == 401

    asked = {"phone": "601 234 567", "turnstile_token": "person"}
    check = post(url("phone-checks"), asked).json()["id"]
    code = re.findall(r"\b\d{6}\b", sent[-1].text)[0]
    confirm = reverse("online-phone-check-confirm", kwargs={"salon": "salon-a", "check_id": check})
    assert post(confirm, {"code": code, "remember": True}).json()["phone"] == PHONE
    assert book_first_hour(shop.manicure, shop.ania, NEXT_WEEK, **natalia).status_code == 201

    # Weeks later: the page knows her, so it asks for nothing.
    known = phone.get(url("me")).json()
    assert known == {"phone": PHONE, **natalia}
    second = book_first_hour(shop.pedicure, shop.ania, LATER, **natalia)
    assert second.status_code == 201
    assert PhoneCheck.objects.count() == 1
    assert Client.objects.get(phone=PHONE).bookings.count() == 2
    assert len(phone.get(url("visits")).json()) == 2


# Booking


def test_a_visit_goes_straight_into_the_calendar(shop, book, api_client_for):
    response = book(note="  Pierwszy raz  ", person=shop.ola.pk)

    assert response.status_code == 201
    booking = Booking.objects.get()
    assert response.json() == {
        "key": visit_key(booking),
        "starts_at": "2027-03-22T12:00:00+01:00",
        "ends_at": "2027-03-22T13:00:00+01:00",
        "services": [{"id": shop.manicure.pk, "name": "Manicure hybrydowy"}],
        "people": ["Ola"],
        "price": "120.00",
        "price_max": None,
        "is_cancelled": False,
        "cancel_until": "2027-03-21T12:00:00+01:00",
    }
    assert (booking.status, booking.source, booking.note) == (
        BookingStatus.SCHEDULED,
        BookingSource.ONLINE,
        "Pierwszy raz",
    )
    assert (booking.client.first_name, booking.client.last_name, booking.client.phone) == (
        "Natalia",
        "Sowa",
        PHONE,
    )
    owner = api_client_for(shop.tenant)
    rows = owner.get(reverse("booking-list"), {"date_from": NEXT_WEEK, "date_to": NEXT_WEEK})
    assert "Natalia" in rows.content.decode()
    history = owner.get(reverse("client-history", args=[booking.client.pk])).json()
    assert history[0]["by_client"] is True


def test_the_price_and_the_length_come_from_the_price_list(shop, book):
    book(price="1.00", duration_minutes=5, items=[{"price": "1.00"}])

    item = Booking.objects.get().items.get()
    assert (item.price, item.duration_minutes) == (shop.manicure.price, 60)


def test_several_services_follow_one_another_with_one_person(shop, book):
    response = book(services=[shop.pedicure.pk, shop.manicure.pk])

    assert response.status_code == 201
    items = list(Booking.objects.get().items.all())
    assert [(item.service, item.staff_member) for item in items] == [
        (shop.pedicure, shop.ania),
        (shop.manicure, shop.ania),
    ]
    assert items[1].starts_at == items[0].ends_at == at(13, 30, NEXT_WEEK)
    assert response.json()["price"] == "270.00"


def test_anyone_is_the_free_person_with_the_fewest_booked_minutes(shop, book):
    staff_visit(shop, shop.ania, at(9, date=NEXT_WEEK))
    assert book().json()["people"] == ["Ola"]


def test_with_equal_minutes_anyone_is_the_first_person_of_the_salon(shop, book):
    assert book().json()["people"] == ["Ania"]


def test_anyone_tries_the_next_person_when_the_first_was_just_taken(shop, book, monkeypatch):
    # Both were free when the hour was checked; then Ania's was taken at the desk.
    def free_people(online, visit):
        staff_visit(shop, shop.ania, at(12, date=NEXT_WEEK))
        return [shop.ania, shop.ola]

    monkeypatch.setattr("online.visits._free_people", free_people)

    assert book().json()["people"] == ["Ola"]


def test_a_taken_hour_gets_a_neutral_answer_and_saves_nothing(shop, book, sent):
    staff_visit(shop, shop.ania, at(12, 30, NEXT_WEEK))

    response = book(person=shop.ania.pk)

    assert (response.status_code, response.json()["code"]) == (409, "taken")
    text = response.content.decode()
    assert "Ania" not in text
    assert "12" not in text
    assert Booking.objects.count() == 1
    assert not Client.objects.filter(phone=PHONE).exists()
    assert not OnlineRequest.objects.exists()
    assert not sent


@pytest.mark.parametrize(
    "start",
    [
        at(10, date=MONDAY),  # in two hours, but the shortest notice is three
        at(12, 7, NEXT_WEEK),  # not an hour the page offers
        at(16, 30, NEXT_WEEK),  # it would end after the shift
        at(12, date=MONDAY - dt.timedelta(days=7)),
        at(12, date=MONDAY + dt.timedelta(days=90)),
    ],
)
def test_only_an_hour_the_page_offers_can_be_booked(shop, book, start):
    shop.shift(shop.ania, MONDAY + dt.timedelta(days=90))

    assert book(starts_at=start.isoformat()).json()["code"] == "taken"


def test_the_choice_is_checked_again(shop, book, tenant_b):
    shop.consultation.is_online_bookable = False
    shop.consultation.save()

    assert "services" in book(services=[shop.consultation.pk]).json()
    assert "services" in book(services=[]).json()
    assert "person" in book(services=[shop.pedicure.pk], person=shop.ola.pk).json()
    shop.ola.bookable_online = False
    shop.ola.save()
    assert "person" in book(person=shop.ola.pk).json()
    assert "note" in book(note="a" * 201).json()
    assert "last_name" in book(last_name=" ").json()
    assert not Booking.objects.exists()


def test_the_page_of_another_salon_sees_nothing_of_this_one(shop, book, tenant_b, browser):
    OnlineBookingSettings.objects.create(tenant=tenant_b, is_enabled=True)
    other = browser_of(tenant_b)
    key = book().json()["key"]
    data = {
        "request_key": str(uuid.uuid4()),
        "services": [shop.manicure.pk],
        "person": shop.ania.pk,
        "starts_at": at(14, date=NEXT_WEEK).isoformat(),
        "first_name": "Natalia",
        "last_name": "Sowa",
    }

    assert "services" in other.post(url("bookings", "salon-b"), data, format="json").json()
    assert other.get(url("visits", "salon-b")).json() == []
    assert other.get(url("visit", "salon-b"), headers={"Visit-Key": key}).status_code == 404
    cancel = other.post(url("visit-cancel", "salon-b"), headers={"Visit-Key": key})
    assert cancel.status_code == 404
    assert Booking.objects.get().status == BookingStatus.SCHEDULED


def test_booking_needs_a_proved_phone(shop, book):
    response = book(APIClient())

    assert (response.status_code, response.json()["code"]) == (401, "phone_needed")
    assert not Booking.objects.exists()


def test_the_same_request_returns_the_same_visit(shop, book, sent):
    key = str(uuid.uuid4())

    first, second = book(request_key=key), book(request_key=key)

    assert first.json() == second.json()
    assert Booking.objects.count() == 1
    assert len(sent) == 1
    # Another phone cannot read a visit with a key it has seen.
    other = book(browser_of(shop.tenant, "+48602222222"), request_key=key)
    assert other.status_code == 201
    assert other.json()["key"] != first.json()["key"]


# The client


def test_the_same_phone_and_name_is_the_same_client(shop, book):
    shop.zofia.phone, shop.zofia.last_name = PHONE, "Żółkiewska"
    shop.zofia.save()
    shop.iwona.phone = PHONE
    shop.iwona.save()
    before = shop.zofia.history.count()

    book(first_name="  zofia ", last_name="ZOLKIEWSKA")

    assert Booking.objects.get().client == shop.zofia
    shop.zofia.refresh_from_db()
    assert (shop.zofia.first_name, shop.zofia.last_name) == ("Zofia", "Żółkiewska")
    assert shop.zofia.history.count() == before


def test_another_name_on_the_same_phone_is_a_new_client(shop, book):
    shop.zofia.phone = PHONE
    shop.zofia.save()

    book()

    assert Booking.objects.get().client not in (shop.zofia, shop.iwona)
    assert Client.objects.filter(phone=PHONE).count() == 2


def test_of_several_cards_the_one_with_the_latest_visit_is_used(shop, book):
    cards = [
        Client.objects.create(
            tenant=shop.tenant, first_name="Natalia", last_name="Sowa", phone=PHONE
        )
        for _ in range(3)
    ]
    staff_visit(shop, shop.ania, at(9), client=cards[0])
    staff_visit(shop, shop.ola, at(11), client=cards[1])
    cards[2].is_archived = True
    cards[2].save()

    book()

    assert Booking.objects.get(source="online").client == cards[1]


def test_consent_to_promotions_is_saved_only_when_ticked(shop, book):
    book()
    assert not ClientConsent.objects.exists()

    book(wants_promotions=True, starts_at=at(12, date=LATER).isoformat())
    consent = ClientConsent.objects.get()
    assert (consent.channel, consent.purpose, consent.granted, consent.source) == (
        ConsentChannel.SMS,
        ConsentPurpose.MARKETING,
        True,
        "online",
    )


def test_the_browser_remembers_who_booked_first(shop, book, browser):
    book()
    book(first_name="Hania", starts_at=at(12, date=LATER).isoformat())

    assert browser.get(url("me")).json()["first_name"] == "Natalia"
    assert Client.objects.filter(phone=PHONE).count() == 2


def test_a_block_counts_for_every_card_with_the_phone(shop, book):
    shop.zofia.phone = PHONE
    shop.zofia.online_blocked_at = timezone.now()
    shop.zofia.online_block_reason = "Trzy razy nie przyszła"
    shop.zofia.save()

    response = book()

    assert (response.status_code, response.json()["code"]) == (403, "blocked")
    assert "nie przyszła" not in response.content.decode()
    assert not Booking.objects.exists()


def test_a_phone_has_a_limited_number_of_open_visits(shop, book):
    shop.online.same_service_days = 0
    shop.online.save()
    assert book().status_code == 201
    assert book(starts_at=at(14, date=NEXT_WEEK).isoformat()).status_code == 201
    third = {"starts_at": at(12, date=LATER).isoformat()}

    assert book(**third).json()["code"] == "too_many_visits"
    # A cancelled visit makes room, and visits booked in the salon do not count.
    booking = Booking.objects.earliest("pk")
    booking.status = BookingStatus.CANCELLED_CLIENT
    booking.save()
    staff_visit(shop, shop.ola, at(9, date=LATER), client=booking.client)
    assert book(**third).status_code == 201


def test_the_same_service_waits_a_week(shop, book):
    shop.shift(shop.ania, NEXT_WEEK + dt.timedelta(days=4))
    friday = at(12, date=NEXT_WEEK + dt.timedelta(days=4)).isoformat()
    assert book().status_code == 201

    assert book(starts_at=friday).json()["code"] == "same_service"
    assert book(starts_at=friday, services=[shop.pedicure.pk]).status_code == 201


@pytest.fixture
def busy(shop, book):
    """Natalia has a pedicure with Ania, 12:00-13:30, and may book two more visits. Ola is free."""
    shop.online.max_open_visits = 3
    shop.online.save()
    assert book(services=[shop.pedicure.pk]).status_code == 201
    return shop


@pytest.mark.parametrize(("hour", "minute"), [(11, 15), (12, 0), (12, 30), (13, 15)])
def test_a_client_cannot_be_in_two_places_at_once(busy, book, sent, hour, minute):
    sent.clear()

    response = book(
        person=busy.ola.pk,
        starts_at=at(hour, minute, date=NEXT_WEEK).isoformat(),
        first_name=" natalia",
        last_name="SOWA",
    )

    assert (response.status_code, response.json()["code"]) == (409, "overlapping")
    assert response.json()["detail"] == "Masz już wizytę o tej porze. Wybierz inną godzinę."
    assert Booking.objects.count() == 1
    assert not sent


def test_every_service_of_the_new_visit_counts(busy, book):
    # 10:00-11:00 alone would be fine; with the second service it lasts until 12:30.
    both = [busy.manicure.pk, busy.pedicure.pk]
    busy.online.same_service_days = 0
    busy.online.save()

    response = book(services=both, starts_at=at(10, date=NEXT_WEEK).isoformat())

    assert response.json()["code"] == "overlapping"


@pytest.mark.parametrize(("hour", "minute"), [(11, 0), (13, 30)])
def test_visits_that_only_touch_do_not_overlap(busy, book, hour, minute):
    starts_at = at(hour, minute, date=NEXT_WEEK).isoformat()

    assert book(person=busy.ola.pk, starts_at=starts_at).status_code == 201


def test_a_family_with_one_number_may_come_at_the_same_time(busy, book):
    assert book(person=busy.ola.pk, first_name="Hanna").status_code == 201


def test_a_cancelled_visit_does_not_overlap(busy, book):
    booking = Booking.objects.get()
    booking.status = BookingStatus.CANCELLED_CLIENT
    booking.save()

    assert book(person=busy.ola.pk).status_code == 201


def test_a_visit_booked_in_the_salon_is_not_revealed(shop, book):
    natalia = Client.objects.create(
        tenant=shop.tenant, first_name="Natalia", last_name="Sowa", phone=PHONE
    )
    staff_visit(shop, shop.ania, at(12, date=NEXT_WEEK), shop.pedicure, natalia)

    assert book(person=shop.ola.pk).status_code == 201


def test_a_visit_in_another_salon_does_not_overlap(shop, book, tenant_b):
    natalia = Client.objects.create(
        tenant=tenant_b, first_name="Natalia", last_name="Sowa", phone=PHONE
    )
    category = ServiceCategory.objects.create(tenant=tenant_b, name="Brwi")
    henna = category.services.create(tenant=tenant_b, name="Henna", duration_minutes=60, price=50)
    ewa = StaffMember.objects.create(tenant=tenant_b, first_name="Ewa", last_name="Lis")
    staff_visit(shop, ewa, at(12, date=NEXT_WEEK), henna, natalia, BookingSource.ONLINE)

    assert book().status_code == 201


# Several requests at once


def at_once(*calls) -> list[int]:
    start = threading.Barrier(len(calls))
    results: list[int] = []

    def run(call):
        try:
            start.wait()
            results.append(call())
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return sorted(results)


def request_data(shop, **changes):
    return {
        "request_key": str(uuid.uuid4()),
        "services": [shop.pedicure.pk],
        "starts_at": at(12, date=NEXT_WEEK).isoformat(),
        "first_name": "Natalia",
        "last_name": "Sowa",
    } | changes


@pytest.mark.django_db(transaction=True)
def test_two_clients_get_the_last_free_hour_once(shop):
    opening_hours(shop.tenant)
    browsers = [browser_of(shop.tenant), browser_of(shop.tenant, "+48602222222")]
    data = [request_data(shop) for _ in browsers]

    results = at_once(
        *(
            lambda client=client, body=body: (
                client.post(url("bookings"), body, format="json").status_code
            )
            for client, body in zip(browsers, data, strict=True)
        )
    )

    assert results == [201, 409]
    assert Booking.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_a_double_tap_makes_one_visit(shop, sent):
    opening_hours(shop.tenant)
    first = browser_of(shop.tenant)
    second = APIClient()
    second.cookies.update(first.cookies)
    data = request_data(shop)

    results = at_once(
        lambda: first.post(url("bookings"), data, format="json").status_code,
        lambda: second.post(url("bookings"), data, format="json").status_code,
    )

    assert results == [201, 201]
    assert Booking.objects.count() == 1
    assert Client.objects.filter(phone=PHONE).count() == 1
    assert len(sent) == 1


# The confirmation


def test_the_confirmation_goes_at_once_with_the_link(shop, book, sent):
    book()

    booking = Booking.objects.get()
    link = visit_link(booking)
    assert link == f"http://umow.test/salon-a/w#{visit_key(booking)}"
    assert [(sms.to, sms.text) for sms in sent] == [
        (
            PHONE,
            "Natalia, potwierdzamy wizyte pon 22.03 o 12:00: Manicure hybrydowy. "
            f"Salon A, Polna 1, Warszawa\nOdwolanie: {link}",
        )
    ]
    message = Message.objects.get()
    assert (message.kind, message.status, message.booking) == (
        MessageKind.CONFIRMATION,
        MessageStatus.SENT,
        booking,
    )


def test_it_goes_in_quiet_hours_too(shop, book, sent, monkeypatch):
    now = at(23, 30).astimezone(dt.UTC)
    monkeypatch.setattr("online.times.timezone.now", lambda: now)
    RememberedPhone.objects.update(expires_at=now + dt.timedelta(days=1))

    assert book().status_code == 201
    assert len(sent) == 1


def test_a_salon_can_place_the_link_in_its_own_text(shop, book, sent):
    template = template_for(shop.tenant, MessageKind.CONFIRMATION, Channel.SMS)
    template.text = "{imie}, do zobaczenia {data}! {link_wizyty} {salon}"
    template.save()

    book()

    link = visit_link(Booking.objects.get())
    assert sent[0].text == f"Natalia, do zobaczenia pon 22.03! {link} Salon A"


def refuse_notifications(client):
    ClientConsent.objects.create(
        tenant=client.tenant,
        client=client,
        channel=ConsentChannel.SMS,
        purpose=ConsentPurpose.NOTIFICATIONS,
        granted=False,
        source="reception",
    )


def test_an_earlier_refusal_stops_the_confirmation_but_not_the_visit(shop, book, sent):
    shop.zofia.phone = PHONE
    shop.zofia.save()
    refuse_notifications(shop.zofia)

    assert book(first_name="Zofia", last_name="Lis").status_code == 201
    assert Message.objects.get().status == MessageStatus.SKIPPED
    assert not sent


def test_the_reminder_of_an_online_visit_needs_no_consent_either(shop, book):
    book()
    online = Booking.objects.get()
    staff_visit(shop, shop.ola, at(9, date=NEXT_WEEK), client=online.client)

    create_due_reminders(at(13, date=NEXT_WEEK - dt.timedelta(days=1)))

    reminders = Message.objects.filter(kind=MessageKind.REMINDER)
    assert set(reminders.values_list("booking__source", "status")) == {
        ("online", MessageStatus.SCHEDULED),
        ("staff", MessageStatus.SKIPPED),
    }


def test_a_visit_stays_when_the_sms_does_not_go(shop, book, monkeypatch):
    broken = FakeSmsProvider(SmsError("SMSAPI: timeout"))
    monkeypatch.setattr("messaging.outbox.get_sms_provider", lambda: broken)

    assert book().status_code == 201
    message = Message.objects.get()
    assert (message.status, message.attempts) == (MessageStatus.SCHEDULED, 1)


def test_a_waiting_confirmation_does_not_go_after_the_visit_is_cancelled(shop, book, sent):
    book()
    message = Message.objects.get()
    message.status = MessageStatus.SCHEDULED
    message.save()
    sent.clear()
    Booking.objects.update(status=BookingStatus.CANCELLED_SALON)

    run_outbox()

    message.refresh_from_db()
    assert message.status == MessageStatus.CANCELLED
    assert not sent


# "Twoje wizyty"


def test_own_visits_are_those_booked_online_from_the_phone(shop, book, browser):
    book()
    client = Booking.objects.get().client
    staff_visit(shop, shop.ola, at(9, date=NEXT_WEEK), client=client)
    past = staff_visit(shop, shop.ania, at(9), client=client, source=BookingSource.ONLINE)
    Booking.objects.filter(pk=past.pk).update(status=BookingStatus.COMPLETED)
    shop.zofia.phone = "+48602222222"
    shop.zofia.save()
    staff_visit(
        shop, shop.ola, at(11, date=NEXT_WEEK), client=shop.zofia, source=BookingSource.ONLINE
    )
    for item in past.items.all():
        item.starts_at -= dt.timedelta(days=7)
        item.ends_at -= dt.timedelta(days=7)
        item.save()

    rows = browser.get(url("visits")).json()

    assert [(row["starts_at"][:10], row["cancel_until"] is None) for row in rows] == [
        ("2027-03-22", False),
        ("2027-03-08", True),
    ]
    nobody = APIClient().get(url("visits"))
    assert (nobody.status_code, nobody.json()["code"]) == (401, "phone_needed")


def test_a_new_owner_of_the_number_does_not_see_the_old_visits(shop, book):
    book()
    client = Booking.objects.get().client
    client.phone = "+48609999999"
    client.save()

    assert browser_of(shop.tenant).get(url("visits")).json() == []
    assert len(browser_of(shop.tenant, "+48609999999").get(url("visits")).json()) == 1


# The link


def test_the_link_shows_the_visit_and_cancels_it_after_a_question(shop, book, api_client_for):
    header = {"Visit-Key": book().json()["key"]}
    anyone = APIClient()

    assert anyone.get(url("visit"), headers=header).json()["is_cancelled"] is False
    assert Booking.objects.get().status == BookingStatus.SCHEDULED

    first = anyone.post(url("visit-cancel"), headers=header)
    second = anyone.post(url("visit-cancel"), headers=header)

    assert (first.status_code, first.json()["is_cancelled"]) == (200, True)
    assert second.json() == first.json() == anyone.get(url("visit"), headers=header).json()
    booking = Booking.objects.get()
    assert (booking.status, booking.cancel_reason) == ("cancelled_client", "client")
    history = api_client_for(shop.tenant).get(reverse("booking-history", args=[booking.pk]))
    assert [entry["by_client"] for entry in history.json()] == [True, True]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda key: "",
        lambda key: key[:-1] + ("a" if key[-1] != "a" else "b"),
        lambda key: key.partition("-")[0],
        lambda key: f"{int(key.partition('-')[0]) + 1}-{key.partition('-')[2]}",
        lambda key: key + "a",
        lambda key: "9" * 40 + "-abc",
        lambda key: "²-abc",
    ],
)
def test_a_changed_link_shows_nothing(shop, book, spoil):
    header = {"Visit-Key": spoil(book().json()["key"]).encode("utf-8").decode("latin-1")}

    for response in (
        APIClient().get(url("visit"), headers=header),
        APIClient().post(url("visit-cancel"), headers=header),
    ):
        assert (response.status_code, response.json()["code"]) == (404, "link_ended")
    assert Booking.objects.get().status == BookingStatus.SCHEDULED


def test_cancelling_online_ends_before_the_visit(shop, book, monkeypatch):
    header = {"Visit-Key": book().json()["key"]}
    start = at(12, date=NEXT_WEEK)

    def later(moment):
        monkeypatch.setattr("online.times.timezone.now", lambda: moment.astimezone(dt.UTC))

    later(start - dt.timedelta(hours=23, minutes=59))
    assert APIClient().get(url("visit"), headers=header).json()["cancel_until"] is None
    response = APIClient().post(url("visit-cancel"), headers=header)
    assert (response.status_code, response.json()["code"]) == (400, "too_late")
    later(start)
    assert APIClient().get(url("visit"), headers=header).status_code == 404
    assert Booking.objects.get().status == BookingStatus.SCHEDULED


def test_a_cancelled_hour_is_free_again_on_the_page(shop, book):
    query = {
        "services": shop.manicure.pk,
        "person": shop.ania.pk,
        "date": NEXT_WEEK.isoformat(),
        "days": 1,
    }

    def is_free() -> bool:
        day = APIClient().get(url("times"), query).json()["days"][0]
        return at(12, date=NEXT_WEEK) in [dt.datetime.fromisoformat(time) for time in day["times"]]

    assert is_free()
    key = book(person=shop.ania.pk).json()["key"]
    assert not is_free()
    APIClient().post(url("visit-cancel"), headers={"Visit-Key": key})
    assert is_free()


def test_a_deleted_visit_has_no_link(shop, book):
    header = {"Visit-Key": book().json()["key"]}
    Booking.objects.update(status=BookingStatus.DELETED)

    assert APIClient().get(url("visit"), headers=header).status_code == 404


@pytest.mark.parametrize("name", ["bookings", "visit-cancel"])
def test_changes_need_the_csrf_token(shop, name):
    assert APIClient(enforce_csrf_checks=True).post(url(name)).status_code == 403


def test_old_request_keys_are_deleted(shop, book):
    book()
    OnlineRequest.objects.update(created_at=timezone.now() - dt.timedelta(days=31))

    delete_old_phone_checks()

    assert not OnlineRequest.objects.exists()
    assert Booking.objects.exists()


# The templates of the salon


def test_the_link_is_for_messages_before_the_visit_and_an_open_page(shop, api_client_for):
    owner = api_client_for(shop.tenant)
    templates = {
        (row["kind"], row["channel"]): row["id"]
        for row in owner.get(reverse("message-template-list")).json()
    }

    def save(kind):
        address = reverse("message-template-detail", args=[templates[kind, "sms"]])
        return owner.patch(address, {"text": "Wizyta: {link_wizyty}"}, format="json").status_code

    assert [save("reminder"), save("confirmation"), save("moved")] == [200, 200, 400]
    shop.online.is_enabled = False
    shop.online.save()
    assert save("reminder") == 400


def test_the_preview_counts_the_link_of_the_confirmation(shop, api_client_for):
    owner = api_client_for(shop.tenant)
    data = {"kind": "confirmation", "channel": "sms", "text": "{imie}, do zobaczenia!"}

    def preview():
        response = owner.post(reverse("message-template-preview"), data, format="json")
        return response.json()["longest"]

    assert "http://umow.test/salon-a/w#" in preview()["text"]
    assert preview()["sms"]["characters"] > 70
    shop.online.is_enabled = False
    shop.online.save()
    assert "umow.test" not in preview()["text"]
