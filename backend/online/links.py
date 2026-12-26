"""The link to one visit in its messages (ADR 017). It is calculated, so every message can build
the same one again, and nothing about it is stored."""

import base64

from django.conf import settings
from django.utils.crypto import constant_time_compare, salted_hmac

from bookings.models import Booking
from core.models import Tenant

from .models import OnlineBookingSettings

# 80 bits: too many to guess through a page with a limit of requests, and short for an SMS.
SIGNATURE_BYTES = 10


def _signature(booking_id: int) -> str:
    digest = salted_hmac("online.visit_link", str(booking_id), algorithm="sha256").digest()
    # Letters and digits only: phones cut a link at a "-" or "_" on its end.
    return base64.b32encode(digest[:SIGNATURE_BYTES]).decode().lower()


def visit_key(booking: Booking) -> str:
    return f"{booking.pk}-{_signature(booking.pk)}"


def booking_id(key: str) -> int | None:
    """The visit of a key with a right signature."""
    number, _separator, signature = key.partition("-")
    if not (number.isascii() and number.isdigit() and len(number) < 19):
        return None
    right = constant_time_compare(signature, _signature(int(number)))
    return int(number) if right else None


def page_link(slug: str) -> str:
    return f"{settings.BOOKING_PAGE_URL}/{slug}"


def visit_link(booking: Booking) -> str:
    # After the "#", so the key does not reach the logs of a server.
    return f"{page_link(booking.tenant.slug)}/w#{visit_key(booking)}"


def is_page_open(tenant: Tenant) -> bool:
    return OnlineBookingSettings.objects.filter(tenant=tenant, is_enabled=True).exists()
