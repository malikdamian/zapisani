"""What a salon offers online, and what is missing before its page can open."""

from django.db.models import QuerySet, TextChoices
from django.utils.translation import gettext_lazy as _

from core.models import Tenant
from services.models import Service
from staff.models import StaffMember

from .models import OnlineBookingSettings


class Missing(TextChoices):
    TERMS = "terms", _("Fill in the terms.")
    PRIVACY_NOTICE = "privacy_notice", _("Fill in the privacy notice.")
    SERVICES = "services", _("Choose at least one service with a length for online booking.")
    PEOPLE = "people", _("Switch on online booking for at least one person.")
    PEOPLE_SERVICES = (
        "people_services",
        _("Nobody who can be booked online does any of the online services."),
    )


def online_settings(tenant: Tenant) -> OnlineBookingSettings:
    settings, _created = OnlineBookingSettings.objects.get_or_create(tenant=tenant)
    return settings


def online_people(tenant: Tenant) -> QuerySet[StaffMember]:
    return StaffMember.objects.for_tenant(tenant).filter(
        is_active=True, takes_bookings=True, bookable_online=True
    )


def online_services(tenant: Tenant) -> QuerySet[Service]:
    """Services marked for the page. A client can choose one only if somebody online does it."""
    return Service.objects.for_tenant(tenant).filter(
        is_online_bookable=True, is_archived=False, duration_minutes__isnull=False
    )


def missing_texts(terms: str, privacy_notice: str) -> list[Missing]:
    missing = []
    if not terms.strip():
        missing.append(Missing.TERMS)
    if not privacy_notice.strip():
        missing.append(Missing.PRIVACY_NOTICE)
    return missing


def missing_offer(tenant: Tenant) -> list[Missing]:
    """Why nothing can be booked."""
    services, people = online_services(tenant), online_people(tenant)
    missing = []
    if not services.exists():
        missing.append(Missing.SERVICES)
    if not people.exists():
        missing.append(Missing.PEOPLE)
    if not missing and not services.filter(staff_links__staff_member__in=people).exists():
        missing.append(Missing.PEOPLE_SERVICES)
    return missing
