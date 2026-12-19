import datetime as dt

import pytest
from django.urls import reverse

from clients.models import Client
from messaging.models import Message, MessageStatus

DONE = 1773568800  # 2026-03-15 10:00 UTC


@pytest.fixture(autouse=True)
def _secret(settings):
    settings.SMSAPI_REPORT_SECRET = "s3cret"


@pytest.fixture
def sent(tenant_a):
    client = Client.objects.create(tenant=tenant_a, first_name="Natalia", last_name="Sowa")
    return Message.objects.create(
        tenant=tenant_a,
        client=client,
        kind="reminder",
        channel="sms",
        recipient="+48601234567",
        text="Dzien dobry",
        status=MessageStatus.SENT,
        provider_id="1460969715572091219",
    )


def report(client, secret="s3cret", method="get", **params):
    url = reverse("messaging-delivery-report", args=[secret])
    return getattr(client, method)(url, params)


def test_a_delivery_report_marks_the_message_delivered(client, sent):
    response = report(
        client, MsgId=sent.provider_id, idx=sent.idx, status="404", donedate=str(DONE)
    )

    assert (response.status_code, response.content) == (200, b"OK")
    sent.refresh_from_db()
    assert sent.status == MessageStatus.DELIVERED
    assert sent.delivered_at == dt.datetime(2026, 3, 15, 10, tzinfo=dt.UTC)


@pytest.mark.parametrize(("status", "error"), [("405", "UNDELIVERED"), ("402", "EXPIRED")])
def test_an_undelivered_report_marks_the_message_failed(client, sent, status, error):
    report(client, method="post", MsgId=sent.provider_id, idx=sent.idx, status=status)

    sent.refresh_from_db()
    assert (sent.status, sent.error) == (MessageStatus.FAILED, f"SMSAPI {status} {error}")


def test_reports_come_in_batches(client, sent, tenant_a):
    other = Message.objects.create(
        tenant=tenant_a, client=sent.client, kind="manual", channel="sms", status="sent"
    )

    report(
        client,
        MsgId=f"{sent.provider_id},",
        idx=f"{sent.idx},{other.idx}",
        status="404,407",
        donedate=f"{DONE},{DONE}",
    )

    sent.refresh_from_db()
    other.refresh_from_db()
    assert (sent.status, other.status) == (MessageStatus.DELIVERED, MessageStatus.FAILED)


@pytest.mark.parametrize("status", ["403", "409", "410", "408", "401"])
def test_reports_without_news_change_nothing(client, sent, status):
    assert report(client, MsgId=sent.provider_id, idx=sent.idx, status=status).content == b"OK"

    sent.refresh_from_db()
    assert sent.status == MessageStatus.SENT


def test_a_wrong_secret_or_no_secret_is_not_found(client, sent, settings):
    params = {"MsgId": sent.provider_id, "idx": sent.idx, "status": "404"}

    assert report(client, secret="guess", **params).status_code == 404
    settings.SMSAPI_REPORT_SECRET = ""
    assert report(client, secret="s3cret", **params).status_code == 404
    sent.refresh_from_db()
    assert sent.status == MessageStatus.SENT


def test_unknown_or_mismatched_messages_are_ignored_but_answered(client, sent):
    assert report(client, MsgId="1", idx="unknown", status="404").content == b"OK"
    assert report(client, MsgId="other-id", idx=sent.idx, status="405").content == b"OK"

    sent.refresh_from_db()
    assert sent.status == MessageStatus.SENT


def test_a_late_report_does_not_change_a_delivered_message(client, sent):
    report(client, MsgId=sent.provider_id, idx=sent.idx, status="404", donedate=str(DONE))
    report(client, MsgId=sent.provider_id, idx=sent.idx, status="406")

    sent.refresh_from_db()
    assert sent.status == MessageStatus.DELIVERED


def test_odd_parameters_are_skipped(client, sent):
    assert report(client, idx=sent.idx, status="DELIVERED").content == b"OK"
    assert report(client).content == b"OK"
