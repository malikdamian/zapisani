"""What the calendar says about the forms of a visit, without any answers (TRT-5)."""

import datetime as dt
from collections import defaultdict
from collections.abc import Collection, Iterable

from django.db.models import Exists, OuterRef, QuerySet, TextChoices
from django.db.models.expressions import Combinable
from django.utils import timezone
from django.utils.translation import pgettext_lazy

from bookings.models import Booking
from bookings.visits import visit_day
from clients.models import Client
from core.models import Tenant

from .models import (
    FormKind,
    FormVersion,
    SignedForm,
    SigningSession,
    SigningStatus,
    TreatmentDecision,
)
from .signed_forms import is_minor
from .signing import first_approved_on, missing_versions
from .templates import versions_in_use


class VisitFormState(TextChoices):
    MISSING = "missing", pgettext_lazy("form", "No form")
    WAITING = "waiting", pgettext_lazy("form", "Waiting for the signature")
    NEEDS_GUARDIAN = "needs_guardian", pgettext_lazy("form", "Needs a parent's signature")
    TO_CHECK = "to_check", pgettext_lazy("form", "To check")
    NOT_DONE = "not_done", pgettext_lazy("form", "Treatment not done")
    SIGNED = "signed", pgettext_lazy("form", "Signed")


def visit_states(bookings: Collection[Booking]) -> dict[int, VisitFormState | None]:
    """The state of each visit, None when there is nothing to say. The visits belong to one
    business; the number of queries does not depend on how many there are."""
    if not bookings:
        return {}
    tenant = next(iter(bookings)).tenant
    versions = versions_in_use(
        tenant,
        FormKind.CONSENT,
        {item.service_id for booking in bookings for item in booking.items.all()},
    )
    signed: dict[int, list[SignedForm]] = defaultdict(list)
    forms = SignedForm.objects.filter(booking__in=bookings, voided_at=None)
    for form in forms.select_related("version").defer("content", "version__blocks"):
        signed[form.booking_id].append(form)
    # Ordered by pk, so the last session of a visit stays.
    last = {
        session.booking_id: session
        for session in SigningSession.objects.filter(booking__in=bookings).order_by("pk")
    }
    return {
        booking.pk: _state(booking, versions, signed[booking.pk], last.get(booking.pk))
        for booking in bookings
    }


def visit_state(booking: Booking) -> VisitFormState | None:
    return visit_states([booking])[booking.pk]


def _state(
    booking: Booking,
    versions: dict[int, FormVersion],
    forms: Iterable[SignedForm],
    last: SigningSession | None,
) -> VisitFormState | None:
    services = [item.service_id for item in booking.items.all()]
    if not services:
        return None
    day = visit_day(booking)
    signed = [form for form in forms if form.signed_on == day]
    if booking.is_active:
        if last is not None and last.is_open:
            return VisitFormState.WAITING
        used = [versions[service] for service in services if service in versions]
        needed = [version for version in used if first_approved_on(version, booking.tenant) <= day]
        if missing_versions(needed, signed):
            alone = last is not None and last.status == SigningStatus.NO_GUARDIAN
            if alone or is_minor(booking.client, day):
                return VisitFormState.NEEDS_GUARDIAN
            return VisitFormState.MISSING
    if not signed:
        return None
    if any(form.needs_check for form in signed):
        return VisitFormState.TO_CHECK
    if any(form.decision == TreatmentDecision.NOT_DONE for form in signed):
        return VisitFormState.NOT_DONE
    return VisitFormState.SIGNED


def with_changed_forms(since: dt.datetime) -> Combinable:
    """Visits whose state may have changed after ``since``: signing does not save the visit."""
    visit = OuterRef("pk")
    sessions: QuerySet[SigningSession] = SigningSession.objects.filter(booking=visit)
    return (
        Exists(sessions.filter(updated_at__gt=since))
        | Exists(SignedForm.objects.filter(booking=visit, updated_at__gt=since))
        | Exists(
            sessions.filter(
                status=SigningStatus.WAITING, expires_at__gt=since, expires_at__lte=timezone.now()
            )
        )
    )


def needs_guardian(tenant: Tenant, client: Client, services: Iterable[int], day: dt.date) -> bool:
    """Whether a parent has to come and sign, for the reminder while booking."""
    return bool(is_minor(client, day)) and bool(versions_in_use(tenant, FormKind.CONSENT, services))
