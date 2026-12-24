"""The state of the forms in the calendar (TRT-5): how it is worked out, what refreshes it, and that
nobody without ``treatment_records`` gets the answers from any endpoint."""

import datetime as dt

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from bookings.models import BookingItem, BookingStatus
from core.models import Membership, Role
from core.tests.test_tenant_isolation import api_views
from treatments.models import FormVersion, SignedForm, SigningSession

from .conftest import forms_url, hand_over
from .test_signed_forms import (
    NO_GUARDIAN,
    answer,
    born,
    device,  # noqa: F401
    form_url,
    sign,
    submission,
    unfrozen,
    years_ago,
)

pytestmark = pytest.mark.django_db

CALENDAR = reverse("booking-calendar")
SECRET = "Euthyrox-75"


def today():
    return timezone.localdate()


def states(client, **params):
    params = params or {
        "start": str(today() - dt.timedelta(days=1)),
        "end": str(today() + dt.timedelta(days=1)),
    }
    response = client.get(CALENDAR, params)
    assert response.status_code == 200, response.json()
    return {row["id"]: row["form_state"] for row in response.json()}


@pytest.fixture
def flagged(device, visit):  # noqa: F811
    """A signed form with an answer to check and its details."""
    hand_over(device, visit)
    response = sign(device, submission(answers=[answer("pregnancy", "yes", SECRET)]))
    assert response.status_code == 200, response.json()
    return SignedForm.objects.get()


class TestInTheCalendar:
    def test_each_step(self, owner, device, visit):  # noqa: F811
        assert states(owner) == {visit.pk: "missing"}
        hand_over(device, visit)
        assert states(owner) == {visit.pk: "waiting"}
        sign(device, submission(answers=[answer("pregnancy", "yes")]))
        assert states(owner) == {visit.pk: "to_check"}

        url = form_url(SignedForm.objects.get(), "decision")
        owner.post(url, {"decision": "not_done", "note": "Ciąża."})
        assert states(owner) == {visit.pk: "not_done"}
        owner.post(url, {"decision": "done"})
        assert states(owner) == {visit.pk: "signed"}

    def test_the_visit_and_its_forms_say_the_same(self, owner, visit):
        booking = owner.get(reverse("booking-detail", kwargs={"pk": visit.pk})).json()

        assert booking["form_state"] == owner.get(forms_url(visit)).json()["state"] == "missing"

    def test_a_visit_without_a_form_says_nothing(self, owner, laser, add_visit, price_list):
        assert states(owner) == {}
        visit = add_visit(0, price_list.henna, status=BookingStatus.CONFIRMED)

        assert states(owner) == {visit.pk: None}

    def test_a_cancelled_visit_needs_no_form(self, owner, visit):
        visit.status = BookingStatus.CANCELLED_CLIENT
        visit.save()

        assert states(owner) == {visit.pk: None}
        assert owner.get(forms_url(visit)).json()["needed"] == []

    def test_a_visit_before_the_form_was_approved_never_needed_one(self, owner, add_visit, laser):
        visit = add_visit(1)

        assert states(owner) == {visit.pk: None}

    def test_a_later_version_does_not_change_that(self, owner, add_visit, laser):
        version = FormVersion.objects.get(template_id=laser["id"])
        FormVersion.objects.filter(pk=version.pk).update(
            published_at=timezone.now() - dt.timedelta(days=5)
        )
        FormVersion.objects.create(
            tenant=version.tenant,
            template=version.template,
            number=2,
            blocks=version.blocks,
            published_at=timezone.now(),
        )
        visit = add_visit(1)

        assert states(owner) == {visit.pk: "missing"}

    def test_the_state_costs_no_query_per_visit(self, owner, visit, add_visit, flagged):
        with CaptureQueriesContext(connection) as one:
            states(owner)
        more = [add_visit(0, status=BookingStatus.CONFIRMED, hour=hour) for hour in (10, 11, 12)]
        hand_over(owner, more[0], "code")

        with CaptureQueriesContext(connection) as four:
            assert len(states(owner)) == 4

        assert len(four) <= len(one)


class TestUnder18:
    def test_the_birth_date_asks_for_a_parent(self, owner, visit, natalia):
        born(natalia, years_ago(17))

        assert states(owner) == {visit.pk: "needs_guardian"}
        assert "birth" not in str(owner.get(forms_url(visit)).json())

    def test_an_adult_and_an_unknown_age_do_not(self, owner, visit, natalia):
        assert states(owner) == {visit.pk: "missing"}
        born(natalia, years_ago(18))

        assert states(owner) == {visit.pk: "missing"}

    def test_a_form_that_ended_without_a_parent(self, owner, device, visit):  # noqa: F811
        hand_over(device, visit)
        device.post(NO_GUARDIAN)

        assert states(owner) == {visit.pk: "needs_guardian"}


class TestTheReminderWhileBooking:
    def check(self, owner, client, service, basia, day):
        start = dt.datetime.combine(day, dt.time(12), dt.UTC)
        item = {"service": service.pk, "staff_member": basia.pk, "starts_at": start.isoformat()}
        data = {"items": [item]} | ({"client": client.pk} if client else {})
        response = owner.post(reverse("booking-check"), data, format="json")
        assert response.status_code == 200, response.json()
        return response.json()["needs_guardian"]

    def test_counts_the_day_of_the_visit(self, owner, laser, natalia, basia, price_list):
        # Her 18th birthday is in 10 days.
        born(natalia, years_ago(18, days=10))
        legs = price_list.legs

        assert self.check(owner, natalia, legs, basia, today() + dt.timedelta(days=5)) is True
        assert self.check(owner, natalia, legs, basia, today() + dt.timedelta(days=15)) is False

    def test_only_with_a_form_and_a_client(self, owner, laser, natalia, basia, price_list):
        born(natalia, years_ago(15))

        assert self.check(owner, natalia, price_list.henna, basia, today()) is False
        assert self.check(owner, None, price_list.legs, basia, today()) is False


class TestRefreshingOtherDevices:
    def changed(self, owner, since):
        return states(owner, changed_since=since.isoformat())

    def test_a_signature_and_a_decision(self, owner, device, visit):  # noqa: F811
        since = timezone.now()
        assert self.changed(owner, since) == {}
        hand_over(device, visit)
        assert self.changed(owner, since) == {visit.pk: "waiting"}
        sign(device, submission(answers=[answer("pregnancy", "yes")]))

        since = timezone.now()
        assert self.changed(owner, since) == {}
        owner.post(form_url(SignedForm.objects.get(), "decision"), {"decision": "done"})
        assert self.changed(owner, since) == {visit.pk: "signed"}

    def test_a_form_whose_time_ended(self, owner, visit):
        hand_over(owner, visit, "code")
        now = timezone.now()
        SigningSession.objects.update(
            expires_at=now - dt.timedelta(seconds=5), updated_at=now - dt.timedelta(minutes=30)
        )

        assert self.changed(owner, now - dt.timedelta(seconds=10)) == {visit.pk: "missing"}
        assert self.changed(owner, now) == {}


def test_the_panel_says_when_she_signed_before(owner, visit, add_visit, flagged):
    earlier = today() - dt.timedelta(days=30)
    with unfrozen():
        SignedForm.objects.update(signed_on=earlier)

    (needed,) = owner.get(forms_url(visit)).json()["needed"]

    assert (needed["name"], needed["previous_on"]) == ("Epilacja laserowa", str(earlier))


def test_the_panel_says_since_when_the_client_fills_it_in(owner, visit):
    hand_over(owner, visit, "code")

    waiting = owner.get(forms_url(visit)).json()["waiting"]

    opened, ends = (dt.datetime.fromisoformat(waiting[key]) for key in ("created_at", "expires_at"))
    assert dt.timedelta(minutes=29) < ends - opened <= dt.timedelta(minutes=30)


@pytest.mark.parametrize("role", [Role.RECEPTION, Role.STAFF])
def test_no_endpoint_gives_the_answers_without_the_flag(
    api_client_for, owner, tenant_a, basia, visit, flagged, role
):
    client = api_client_for(tenant_a, role=role)
    basia.membership = Membership.objects.get(user=client.user)
    basia.save()
    note = "Nie w tym miesiącu"
    owner.post(form_url(flagged, "decision"), {"decision": "not_done", "note": note})
    objects = {
        visit.pk,
        visit.client_id,
        flagged.pk,
        flagged.signing_id,
        flagged.version_id,
        BookingItem.objects.get().pk,
        basia.pk,
    }
    params = {
        "client": visit.client_id,
        "booking": visit.pk,
        "start": str(today()),
        "end": str(today()),
        "month": f"{today():%Y-%m}",
    }

    def bodies(reader):
        for _view, name, actions, _pattern in api_views():
            if name is None or (actions and "get" not in actions):
                continue
            for kwargs in [{}, *({"pk": pk} for pk in objects)]:
                try:
                    url = reverse(name, kwargs=kwargs)
                except NoReverseMatch:
                    continue
                response = reader.get(url, params)
                body = b"" if response.streaming else response.content
                yield name, body.decode(errors="ignore")

    def leaks(reader):
        return {name for name, body in bodies(reader) if SECRET in body or note in body}

    assert states(client) == {visit.pk: "not_done"}
    assert leaks(client) == set()
    # The same walk finds them for the owner, so it does look in the right places.
    assert "signed-form-detail" in leaks(owner)
