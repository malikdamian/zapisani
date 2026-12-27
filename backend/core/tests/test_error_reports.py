"""What leaves the server when something breaks: enough to find the bug, nothing about a client."""

import json
import logging

import pytest
import sentry_sdk
from celery import shared_task
from django.db import IntegrityError
from django.urls import reverse
from rest_framework.test import APIClient
from sentry_sdk.transport import Transport
from sentry_sdk.types import Event

from core import error_reports

pytestmark = pytest.mark.django_db

# Constants, because a report has lines of the source: a value written there would look like a leak.
NAME = "Kowalska"
ALERT = "uczulona"
PHONE = "512 000 111"
EMAIL = "ewa@example.com"
SECRET = "tajne"
PRIVATE = [NAME, ALERT, PHONE, PHONE.replace(" ", ""), EMAIL, SECRET]


class Recorder(Transport):
    def __init__(self):
        super().__init__()
        self.envelopes = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope)

    @property
    def events(self):
        return [event for envelope in self.envelopes if (event := envelope.get_event())]

    @property
    def text(self):
        return b"".join(envelope.serialize() for envelope in self.envelopes).decode()


@pytest.fixture
def sentry():
    recorder = Recorder()
    error_reports.start("https://key@example.com/1", release="abc123", transport=recorder)
    yield recorder
    sentry_sdk.init(default_integrations=False, auto_enabling_integrations=False)


def assert_nothing_private(recorder):
    assert [word for word in PRIVATE if word in recorder.text] == []


def broken_login(monkeypatch, error: Exception):
    def authenticate(request, **credentials):
        client = {"name": NAME, "alert": ALERT}
        assert client
        raise error

    monkeypatch.setattr("core.auth_api.authenticate", authenticate)
    client = APIClient(raise_request_exception=False, headers={"x-note": NAME})
    client.cookies["sessionid"] = SECRET
    return client.post(
        f"{reverse('auth-login')}?q={NAME}",
        {"email": EMAIL, "password": SECRET},
        format="json",
    )


def test_a_broken_request_is_reported_without_its_data(sentry, monkeypatch):
    response = broken_login(monkeypatch, RuntimeError(f"No route to {PHONE}, {EMAIL}"))

    assert response.status_code == 500
    [event] = sentry.events
    assert event["release"] == "abc123"
    assert event["transaction"] == "/api/auth/login/"
    [exception] = event["exception"]["values"]
    assert exception["type"] == "RuntimeError"
    assert exception["value"] == "No route to [number], [e-mail]"
    assert exception["stacktrace"]["frames"][-1]["function"] == "authenticate"
    assert not {"request", "user", "breadcrumbs", "extra", "server_name"} & event.keys()
    assert_nothing_private(sentry)


def test_a_database_error_does_not_quote_the_row(sentry, monkeypatch):
    broken_login(monkeypatch, IntegrityError(f"DETAIL: Key (name)=({NAME}) already exists."))

    [exception] = sentry.events[0]["exception"]["values"]
    assert (exception["type"], exception["value"]) == ("IntegrityError", "")
    assert_nothing_private(sentry)


def test_a_logged_error_goes_without_its_values(sentry):
    logger = logging.getLogger("messaging.outbox")

    logger.info("Sent to %s", NAME)
    logger.warning("Not sent to %s", NAME)
    logger.error("Sending to %s failed", NAME)

    [event] = sentry.events
    assert event["logentry"] == {"message": "Sending to %s failed"}
    assert_nothing_private(sentry)


@shared_task
def broken_task(name):
    raise RuntimeError("broken")


def test_a_broken_task_is_reported_without_its_arguments(sentry):
    broken_task.delay(NAME)

    [event] = sentry.events
    assert event["transaction"] == broken_task.name
    assert_nothing_private(sentry)


def test_an_address_that_is_not_a_route_is_left_out():
    event: Event = {"transaction": f"/api/x/{SECRET}/", "transaction_info": {"source": "url"}}

    assert SECRET not in json.dumps(error_reports.only_safe(event, {}))


def test_without_an_address_nothing_is_sent():
    error_reports.start("")

    assert not sentry_sdk.get_client().dsn
