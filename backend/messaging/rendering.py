"""Template variables (DECISIONS.md "SMS / e-mail") and the text they make for a visit."""

import datetime as dt
import re
from collections.abc import Iterable, Mapping
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from django.db.models.functions import Length
from django.utils.translation import gettext as _

from bookings.models import Booking
from clients.models import Client
from core.models import Tenant
from online.links import page_link, visit_link
from services.models import Service
from staff.models import StaffMember

from .models import MessagingSettings

VARIABLES = (
    "imie",
    "data",
    "godzina",
    "usluga",
    "pracownica",
    "salon",
    "telefon_salonu",
    "adres_salonu",
    "link_opinii",
)
# Only while the visit is ahead: the link ends when it starts.
LINK_VARIABLES = (*VARIABLES, "link_wizyty")
# A campaign is not about a visit.
CAMPAIGN_VARIABLES = ("imie", "salon", "telefon_salonu", "adres_salonu")
# The invitation to the next visit names the service; that visit has no day or hour yet.
RETURN_VARIABLES = ("imie", "usluga", "salon", "telefon_salonu", "adres_salonu")
# The advice about a treatment: a link to the reviews would make it an advertisement.
CARE_VARIABLES = tuple(name for name in VARIABLES if name != "link_opinii")
# The variables that come from the message settings, with their fields.
SETTINGS_VARIABLES = {
    "telefon_salonu": "salon_phone",
    "adres_salonu": "salon_address",
    "link_opinii": "review_link",
}
VARIABLE = re.compile(r"\{(\w+)\}")
WEEKDAYS = ("pon", "wt", "śr", "czw", "pt", "sob", "nd")

# The visit used in the template editor's preview (the mockup's sample).
SAMPLE_VISIT = {
    "imie": "Natalia",
    "data": "wt 22.12",
    "godzina": "10:30",
    "usluga": "manicure hybrydowy",
    "pracownica": "Basia",
}
# Fallbacks for the longest case while the salon has no clients or services yet.
LONGEST_FALLBACK = {
    "imie": "Aleksandra",
    "usluga": "przedłużanie paznokci żelem i pedicure hybrydowy",
    "pracownica": "Małgorzata",
}

Values = Mapping[str, str]


# The longest number of a visit in years to come, and a signature of the usual length.
SAMPLE_VISIT_KEY = "1234567-abcdefghijklmnop"


def unknown_variables(*texts: str, allowed: Iterable[str] = VARIABLES) -> list[str]:
    """The ``{names}`` in the texts that are not ``allowed``, in order of appearance."""
    found: list[str] = []
    for text in texts:
        for name in VARIABLE.findall(text):
            if name not in allowed and name not in found:
                found.append(name)
    return found


def render(text: str, values: Values) -> str:
    """Fills in the variables; an unknown ``{name}`` stays as it is."""
    return VARIABLE.sub(lambda match: values.get(match.group(1), match.group(0)), text)


def empty_variables(values: Values, *texts: str) -> list[str]:
    """The variables in the texts that have no value, in order of appearance: a message with one
    must not go ("prosimy o telefon: .")."""
    used = dict.fromkeys(name for text in texts for name in VARIABLE.findall(text))
    return [name for name in used if name in values and not values[name].strip()]


def empty_variables_text(names: Iterable[str]) -> str:
    """Why a message with these empty variables cannot go, and where to fill them in."""
    names = list(names)
    settings = [name for name in names if name in SETTINGS_VARIABLES]
    others = [f"{{{name}}}" for name in names if name not in SETTINGS_VARIABLES]
    parts = []
    if settings:
        fields = [MessagingSettings._meta.get_field(SETTINGS_VARIABLES[name]) for name in settings]
        labels = ", ".join(str(field.verbose_name) for field in fields)  # type: ignore[union-attr]
        parts.append(_("Missing in the message settings: %(names)s.") % {"names": labels})
    if others:
        parts.append(_("Fill in the text: %(names)s.") % {"names": ", ".join(others)})
    return " ".join(parts)


def date_text(day: dt.date) -> str:
    """``wt 22.12``, as in the salon's messages."""
    return f"{WEEKDAYS[day.weekday()]} {day:%d.%m}"


def time_text(moment: dt.time | dt.datetime) -> str:
    """``8:30``: hours without a leading zero."""
    return f"{moment.hour}:{moment.minute:02d}"


def joined(names: Iterable[str]) -> str:
    """``a, b i c``; every name once, in order."""
    unique = list(dict.fromkeys(name for name in names if name))
    if len(unique) < 2:
        return "".join(unique)
    return f"{', '.join(unique[:-1])} i {unique[-1]}"


def salon_values(tenant: Tenant, settings: MessagingSettings) -> dict[str, str]:
    return {
        "salon": tenant.name,
        "telefon_salonu": settings.salon_phone,
        "adres_salonu": settings.salon_address,
        "link_opinii": settings.review_link,
    }


def visit_values(booking: Booking, settings: MessagingSettings) -> dict[str, str]:
    """The variables for a visit, with every service of it (all items, also of a cancelled one)."""
    items = list(booking.items.select_related("service", "staff_member").order_by("starts_at"))
    zone = ZoneInfo(booking.tenant.time_zone)
    values = salon_values(booking.tenant, settings)
    values["imie"] = booking.client.first_name
    # A visit that is not saved yet, in the preview of its messages, has no link.
    values["link_wizyty"] = visit_link(booking) if booking.pk else ""
    values["usluga"] = joined(item.service.name for item in items)
    values["pracownica"] = joined(item.staff_member.first_name for item in items)
    if items:
        start = items[0].starts_at.astimezone(zone)
        values["data"] = date_text(start.date())
        values["godzina"] = time_text(start)
    else:
        values["data"] = values["godzina"] = ""
    return values


def sample_link(tenant: Tenant) -> dict[str, str]:
    return {"link_wizyty": f"{page_link(tenant.slug)}/w#{SAMPLE_VISIT_KEY}"}


def sample_values(tenant: Tenant, settings: MessagingSettings) -> dict[str, str]:
    return {**SAMPLE_VISIT, **salon_values(tenant, settings), **sample_link(tenant)}


def longest_values(
    tenant: Tenant, settings: MessagingSettings, services_count: int = 2
) -> dict[str, str]:
    """The longest text a template can make in this salon: its longest first names and a visit
    with its two longest services (``services_count``), on a day with the longest name."""
    clients = Client.objects.for_tenant(tenant)
    staff = StaffMember.objects.for_tenant(tenant).filter(is_active=True)
    services = Service.objects.for_tenant(tenant).filter(is_archived=False)
    return {
        **salon_values(tenant, settings),
        **sample_link(tenant),
        "imie": _longest(clients, "first_name") or LONGEST_FALLBACK["imie"],
        "data": "czw 22.12",
        "godzina": "10:30",
        "usluga": joined(_longest_values(services, "name", services_count))
        or LONGEST_FALLBACK["usluga"],
        "pracownica": _longest(staff, "first_name") or LONGEST_FALLBACK["pracownica"],
    }


def _longest_values(queryset: QuerySet[Any], field: str, count: int) -> list[str]:
    return list(
        queryset.annotate(length=Length(field))
        .order_by("-length", "pk")
        .values_list(field, flat=True)[:count]
    )


def _longest(queryset: QuerySet[Any], field: str) -> str:
    return next(iter(_longest_values(queryset, field, 1)), "")


def email_footer(values: Values) -> str:
    """The salon's name, address and phone under every e-mail."""
    return " · ".join(
        part
        for part in (values.get(key, "") for key in ("salon", "adres_salonu", "telefon_salonu"))
        if part
    )


def email_body(text: str, values: Values) -> str:
    footer = email_footer(values)
    body = render(text, values)
    return f"{body}\n\n—\n{footer}" if footer else body
