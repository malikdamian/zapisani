"""Reports of unexpected errors, sent to Sentry.

The app holds health data, and by default the SDK would send request bodies, variables, headers and
the log. So nothing is sent because the SDK collected it: ``only_safe`` builds each report from a
short list of fields, and everything next to errors (logs, traces, sessions) is off.
"""

import logging
import re
from typing import TYPE_CHECKING, Any, cast

import sentry_sdk
from sentry_sdk.integrations.atexit import AtexitIntegration
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.dedupe import DedupeIntegration
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.excepthook import ExcepthookIntegration
from sentry_sdk.integrations.logging import LoggingIntegration

if TYPE_CHECKING:
    from sentry_sdk.transport import Transport
    from sentry_sdk.types import Event, Hint

SAFE_FIELDS = (
    "event_id",
    "timestamp",
    "platform",
    "level",
    "logger",
    "release",
    "environment",
)
SAFE_FRAME_FIELDS = (
    "filename",
    "abs_path",
    "module",
    "function",
    "lineno",
    "in_app",
    "pre_context",
    "context_line",
    "post_context",
)
# The address itself can hold a secret, such as the one of the SMS delivery reports.
SAFE_TRANSACTION_SOURCES = ("route", "task")
# Their messages quote the row: "Key (phone)=(+48...) already exists."
MODULES_WITH_ROWS = ("django.db", "psycopg")

EMAIL = re.compile(r"[^\s@<>\"'(=]+@[^\s@<>\"')]+")
LONG_NUMBER = re.compile(r"\+?\d(?:[\s-]?\d){6,}")


def mask(text: str) -> str:
    return LONG_NUMBER.sub("[number]", EMAIL.sub("[e-mail]", text))


def _safe_exception(exception: dict[str, Any]) -> dict[str, Any]:
    module = exception.get("module") or ""
    has_row = module.startswith(MODULES_WITH_ROWS)
    safe = {
        "type": exception.get("type"),
        "module": module,
        "value": "" if has_row else mask(str(exception.get("value") or "")),
    }
    frames = (exception.get("stacktrace") or {}).get("frames") or []
    if frames:
        safe["stacktrace"] = {
            "frames": [
                {key: frame[key] for key in SAFE_FRAME_FIELDS if key in frame} for frame in frames
            ]
        }
    return safe


def only_safe(event: Event, hint: Hint) -> Event:
    collected = cast(dict[str, Any], event)
    safe = {key: collected[key] for key in SAFE_FIELDS if key in collected}
    if collected.get("exception"):
        safe["exception"] = {
            "values": [_safe_exception(item) for item in collected["exception"]["values"]]
        }
    if collected.get("logentry"):
        # The text before its values are filled in: "Sending message %s failed".
        safe["logentry"] = {"message": mask(str(collected["logentry"].get("message") or ""))}
    source = (collected.get("transaction_info") or {}).get("source")
    if source in SAFE_TRANSACTION_SOURCES:
        safe["transaction"] = collected.get("transaction")
        safe["transaction_info"] = {"source": source}
    return cast("Event", safe)


def start(dsn: str, release: str = "", transport: Transport | None = None) -> None:
    """Without a ``dsn`` nothing is sent."""
    if not dsn:
        return
    sentry_sdk.init(
        dsn=dsn,
        release=release or None,
        environment="production",
        transport=transport,
        before_send=only_safe,
        default_integrations=False,
        auto_enabling_integrations=False,
        integrations=[
            AtexitIntegration(callback=lambda pending, timeout: None),
            CeleryIntegration(propagate_traces=False),
            DedupeIntegration(),
            DjangoIntegration(),
            ExcepthookIntegration(),
            LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=None),
        ],
        max_breadcrumbs=0,
        max_request_body_size="never",
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "url_query_params": {"mode": "off"},
            "http_bodies": [],
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": False,
        },
        auto_session_tracking=False,
        trace_propagation_targets=[],
    )
