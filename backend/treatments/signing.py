"""Handing a form to the client: who may, when, and the lock of the device (TRT-3, ADR 014)."""

import datetime as dt
import hashlib
import secrets
from collections.abc import Iterable

from django.contrib.auth.hashers import check_password
from django.db import transaction
from django.db.models import F, TextChoices
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext, pgettext_lazy
from rest_framework.exceptions import PermissionDenied, ValidationError

from bookings.models import Booking
from bookings.visits import visit_day
from core.models import Membership, Perm, Tenant
from finance.recurring import tenant_today

from .models import (
    FormKind,
    FormTemplate,
    FormVersion,
    SignedForm,
    SigningMode,
    SigningSession,
    SigningStatus,
)
from .templates import current_version, treatment_settings, versions_in_use

SIGNING_TIME = dt.timedelta(minutes=30)
PIN_TRIES = 5


def may_hand_over(membership: Membership, booking: Booking) -> bool:
    """Whoever may book this visit, or opens its forms. ``booking`` is one the member sees."""
    if membership.has_perm(Perm.MANAGE_ALL_BOOKINGS) or membership.has_perm(Perm.TREATMENT_RECORDS):
        return True
    return (
        membership.has_perm(Perm.MANAGE_OWN_BOOKINGS)
        and booking.items.filter(staff_member__membership=membership).exists()
    )


def common_version(tenant: Tenant) -> FormVersion | None:
    common = FormTemplate.objects.for_tenant(tenant).filter(kind=FormKind.COMMON).first()
    return current_version(common) if common else None


def needed_versions(booking: Booking) -> list[FormVersion]:
    """The approved consent forms of the visit's services, each once, in the order of the visit."""
    services = [item.service_id for item in booking.items.all()]
    versions = versions_in_use(booking.tenant, FormKind.CONSENT, services)
    found = {versions[service].pk: versions[service] for service in services if service in versions}
    return list(found.values())


def valid_forms(booking: Booking) -> list[SignedForm]:
    """The forms that count for the visit: not voided and signed on its day, so a visit moved to
    another day needs new ones."""
    return list(
        booking.signed_forms.filter(voided_at=None, signed_on=visit_day(booking))
        .select_related("version__template")
        .order_by("pk")
    )


def missing_versions(
    needed: Iterable[FormVersion], signed: Iterable[SignedForm]
) -> list[FormVersion]:
    # By template: a version approved after she signed does not ask for another signature.
    done = {form.version.template_id for form in signed}
    return [version for version in needed if version.template_id not in done]


class VisitFormState(TextChoices):
    MISSING = "missing", pgettext_lazy("form", "No form")
    WAITING = "waiting", pgettext_lazy("form", "Waiting for the signature")
    NEEDS_GUARDIAN = "needs_guardian", pgettext_lazy("form", "Needs a parent's signature")
    TO_CHECK = "to_check", pgettext_lazy("form", "To check")
    SIGNED = "signed", pgettext_lazy("form", "Signed")


def visit_state(booking: Booking) -> VisitFormState | None:
    """None when no service of the visit has a form."""
    signed = valid_forms(booking)
    needed = needed_versions(booking)
    if not signed and not needed:
        return None
    if waiting_session(booking):
        return VisitFormState.WAITING
    if missing_versions(needed, signed):
        last = booking.signing_sessions.order_by("-pk").first()
        if last is not None and last.status == SigningStatus.NO_GUARDIAN:
            return VisitFormState.NEEDS_GUARDIAN
        return VisitFormState.MISSING
    if any(form.needs_check for form in signed):
        return VisitFormState.TO_CHECK
    return VisitFormState.SIGNED


def waiting_session(booking: Booking) -> SigningSession | None:
    return booking.signing_sessions.filter(
        status=SigningStatus.WAITING, expires_at__gt=timezone.now()
    ).first()


def hash_token(token: str) -> str:
    # The token has 256 random bits, so it needs no slow hash.
    return hashlib.sha256(token.encode()).hexdigest()


def _close_waiting(booking: Booking) -> None:
    for session in booking.signing_sessions.filter(status=SigningStatus.WAITING):
        session.status = SigningStatus.CANCELLED
        session.save()


@transaction.atomic
def hand_over(membership: Membership, booking: Booking, mode: str) -> tuple[SigningSession, str]:
    """Starts the 30 minutes for the client's form and ends an earlier one of this visit. Returns
    the session and, for a QR code, its token, which is not stored."""
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if not may_hand_over(membership, booking):
        raise PermissionDenied(_("You cannot hand over the forms of this visit."))
    if not booking.is_active:
        raise ValidationError({"detail": _("The visit does not take place.")})
    if visit_day(booking) != tenant_today(booking.tenant):
        raise ValidationError({"detail": _("A form is signed on the day of the visit.")})
    needed = needed_versions(booking)
    if not needed:
        raise ValidationError({"detail": _("No service of this visit has an approved form.")})
    versions = missing_versions(needed, valid_forms(booking))
    if not versions:
        raise ValidationError({"detail": _("The forms of this visit are already signed.")})
    common = common_version(booking.tenant)
    if common is None:
        raise ValidationError(
            {"detail": _("Approve the common part of the forms in the settings first.")}
        )
    _close_waiting(booking)
    token = secrets.token_urlsafe(32) if mode == SigningMode.CODE else ""
    session = SigningSession.objects.create(
        tenant=booking.tenant,
        booking=booking,
        common=common,
        mode=mode,
        token_hash=hash_token(token) if token else "",
        expires_at=timezone.now() + SIGNING_TIME,
        handed_over_by=membership.user,
    )
    session.versions.set(versions)
    return session, token


@transaction.atomic
def cancel(membership: Membership, booking: Booking) -> None:
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if not may_hand_over(membership, booking):
        raise PermissionDenied(_("You cannot hand over the forms of this visit."))
    _close_waiting(booking)


def pin_works(signing: SigningSession) -> bool:
    """The PIN opens the device; otherwise only the person's own password does."""
    return bool(treatment_settings(signing.tenant).signing_pin) and signing.pin_tries < PIN_TRIES


def check_pin(signing: SigningSession, pin: str) -> None:
    """Raises ValidationError for a wrong PIN and counts it."""
    # Not in a transaction with the error, which would take the counted try back. The row is
    # raised before the check, so tries sent at once cannot pass the limit together.
    counted = SigningSession.objects.filter(pk=signing.pk, pin_tries__lt=PIN_TRIES).update(
        pin_tries=F("pin_tries") + 1
    )
    stored = treatment_settings(signing.tenant).signing_pin
    if not counted or not stored:
        raise ValidationError({"pin": [_("The PIN no longer works here. Use your password.")]})
    if check_password(pin, stored):
        SigningSession.objects.filter(pk=signing.pk).update(pin_tries=0)
        return
    signing.refresh_from_db(fields=["pin_tries"])
    left = PIN_TRIES - signing.pin_tries
    if left <= 0:
        raise ValidationError({"pin": [_("Wrong PIN. Now only your password works.")]})
    raise ValidationError(
        {
            "pin": [
                ngettext("Wrong PIN. %(count)s try left.", "Wrong PIN. %(count)s tries left.", left)
                % {"count": left}
            ]
        }
    )
