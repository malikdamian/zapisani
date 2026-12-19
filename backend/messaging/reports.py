"""SMSAPI delivery reports (https://www.smsapi.pl/docs, "Callback raportów doręczeń").

SMSAPI calls the ``notify_url`` of a message with up to 5 reports at once: every parameter holds
comma-separated values in the same order. It does not sign the call, so the URL has a secret from
the server environment. It repeats the call until the answer is ``OK``.
"""

import datetime as dt
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import transaction
from django.http import Http404, HttpResponse
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.views import APIView

from .models import Message, MessageStatus

DELIVERED = {404}
FAILED = {402, 405, 406, 407}
# 401 NOT_FOUND and 408 UNKNOWN say nothing new; 403 SENT, 409 QUEUE and 410 ACCEPTED only
# confirm what we know.
NAMES = {
    402: "EXPIRED",
    404: "DELIVERED",
    405: "UNDELIVERED",
    406: "FAILED",
    407: "REJECTED",
}
# A report does not change a message that has already ended.
UPDATABLE = (MessageStatus.SENDING, MessageStatus.SENT)


@dataclass(frozen=True)
class Report:
    provider_id: str
    idx: str
    status: int
    done_at: dt.datetime | None


def parse_reports(params: Mapping[str, str]) -> list[Report]:
    def values(name: str) -> list[str]:
        return params.get(name, "").split(",")

    reports = []
    for provider_id, idx, status, done in zip(
        values("MsgId"), values("idx"), values("status"), values("donedate"), strict=False
    ):
        if not idx or not status.isdigit():
            continue
        done_at = dt.datetime.fromtimestamp(int(done), tz=dt.UTC) if done.isdigit() else None
        reports.append(Report(provider_id, idx, int(status), done_at))
    return reports


def apply_report(report: Report) -> bool:
    """Updates the message of the report; ``False`` when there is nothing to update."""
    if report.status not in DELIVERED | FAILED:
        return False
    with transaction.atomic():
        message = (
            Message.objects.select_for_update().filter(idx=report.idx, status__in=UPDATABLE).first()
        )
        # The message id must match too, so a leaked idx alone changes nothing.
        if message is None or (message.provider_id and message.provider_id != report.provider_id):
            return False
        if report.status in DELIVERED:
            message.status = MessageStatus.DELIVERED
            message.delivered_at = report.done_at
        else:
            message.status = MessageStatus.FAILED
            message.error = f"SMSAPI {report.status} {NAMES[report.status]}"
        message.save(update_fields=["status", "delivered_at", "error", "updated_at"])
    return True


class DeliveryReportView(APIView):
    """``GET`` (as SMSAPI sends it) or ``POST`` with the report parameters; answers ``OK``."""

    authentication_classes = []
    permission_classes = [AllowAny]
    # Not part of the app's API: it is for SMSAPI only.
    schema = None

    def get(self, request: Request, secret: str) -> HttpResponse:
        return self.handle(request.query_params, secret)

    def post(self, request: Request, secret: str) -> HttpResponse:
        params: Any = request.data if request.data else request.query_params
        return self.handle(params, secret)

    def handle(self, params: Mapping[str, str], secret: str) -> HttpResponse:
        expected = settings.SMSAPI_REPORT_SECRET
        if not expected or not secrets.compare_digest(secret, expected):
            raise Http404
        for report in parse_reports(params):
            apply_report(report)
        return HttpResponse("OK", content_type="text/plain")
