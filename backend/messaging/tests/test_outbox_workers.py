"""Two workers at once (ADR 011): a row one worker holds is skipped by the other."""

import datetime as dt
import threading

import pytest
from django.db import connection, transaction

from bookings.tests.conftest import at
from clients.models import ConsentChannel
from messaging.models import Message, MessageStatus
from messaging.outbox import claim_due_messages, create_due_reminders
from sales.tests.conftest import visit

from .conftest import consent
from .test_outbox import DUE, TUESDAY


@pytest.mark.django_db(transaction=True)
def test_two_workers_never_take_the_same_row(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    visit(salon, start=at(10, date=TUESDAY))
    visit(salon, salon.ola, start=at(10, date=TUESDAY))
    create_due_reminders(DUE)
    held, done = threading.Event(), threading.Event()
    taken_by_other: list[int] = []

    def other_worker():
        try:
            with transaction.atomic():
                row = Message.objects.select_for_update().order_by("pk")[0]
                taken_by_other.append(row.pk)
                held.set()
                done.wait(timeout=10)
        finally:
            connection.close()

    worker = threading.Thread(target=other_worker)
    worker.start()
    assert held.wait(timeout=10)
    try:
        claimed = claim_due_messages(DUE + dt.timedelta(minutes=1))
    finally:
        done.set()
        worker.join()

    assert len(claimed) == 1
    assert claimed[0].pk not in taken_by_other
    statuses = dict(Message.objects.values_list("pk", "status"))
    assert statuses[taken_by_other[0]] == MessageStatus.SCHEDULED
