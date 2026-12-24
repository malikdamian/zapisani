"""What the client signs (TRT-3): the content of the forms, the checks and the frozen copy."""

import base64
import binascii
import datetime as dt
import hashlib
import io
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from dateutil.relativedelta import relativedelta
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Prefetch, Q, TextChoices
from django.utils import timezone
from django.utils.translation import gettext as _
from PIL import Image
from rest_framework.exceptions import ValidationError

from bookings.models import Booking, BookingItem
from bookings.visits import visit_day
from clients.merge import on_merge
from clients.models import Client
from core.models import User
from finance.recurring import tenant_today

from .blocks import HEALTH_CONSENT, Block, BlockType, Signer, fill
from .models import (
    FormVersion,
    GuardianRole,
    SignedForm,
    SigningSession,
    SigningStatus,
    TreatmentDecision,
)
from .tasks import make_signed_form_pdf
from .templates import salon_values

ADULT_AGE = 18
PREVIOUS_FORM_MONTHS = 12
MAX_SIGNATURE_SIZE = 300 * 1024
# A small file can still unpack to a huge picture.
MAX_SIGNATURE_PIXELS = 8_000_000


class Answer(TextChoices):
    YES = "yes", "Yes"
    NO = "no", "No"
    # On a question that can raise a flag it always does.
    UNKNOWN = "unknown", "I don't know"


class SigningClosed(Exception):
    """The form was signed, cancelled or expired before the answers came: the API answers 409."""


@dataclass
class GuardianPart:
    name: str
    role: str
    ticked: set[str]
    signature: str


@dataclass
class Submission:
    answers: dict[str, dict[str, str]]
    ticked: set[str]
    signature: str
    # Only asked without a full birth date on the client card.
    adult: bool | None = None
    guardian: GuardianPart | None = None
    use_previous: bool = False


@dataclass
class ClientForm:
    """One form of the visit with its texts filled in."""

    version: FormVersion
    treatments: list[str]
    blocks: list[Block]
    previous: SignedForm | None


@dataclass
class ClientContent:
    """Everything the client reads before signing."""

    booking: Booking
    treatments: list[str]
    common: list[Block]
    forms: list[ClientForm] = field(default_factory=list)
    # None: the card has no full birth date, so the form asks.
    minor: bool | None = None


def birth_date(client: Client) -> dt.date | None:
    if not (client.birth_day and client.birth_month and client.birth_year):
        return None
    try:
        return dt.date(client.birth_year, client.birth_month, client.birth_day)
    except ValueError:
        return None


def is_minor(client: Client, day: dt.date) -> bool | None:
    """Whether the client is under 18 on ``day``; None without a full birth date. She is of age
    from the first minute of her 18th birthday."""
    born = birth_date(client)
    return None if born is None else day < born + relativedelta(years=ADULT_AGE)


def _filled(blocks: Iterable[Block], values: dict[str, str]) -> list[Block]:
    def one(value: Any) -> Any:
        if isinstance(value, str):
            return fill(value, values)
        return [fill(line, values) for line in value] if isinstance(value, list) else value

    texts = ("title", "text", "details", "items")
    return [
        {key: one(value) if key in texts else value for key, value in block.items()}
        for block in blocks
    ]


def previous_form(client: Client, version: FormVersion, day: dt.date) -> SignedForm | None:
    """Her last form with the same version, signed in the last 12 months. Answers from before she
    withdrew the consent to store them are not used again."""
    withdrawal = client.health_consent_withdrawals.first()
    return (
        SignedForm.objects.filter(
            Q(signed_at__gt=withdrawal.created_at) if withdrawal else Q(),
            client=client,
            version=version,
            voided_at=None,
            signed_on__gte=day - relativedelta(months=PREVIOUS_FORM_MONTHS),
        )
        .order_by("-signed_at", "-pk")
        .first()
    )


def client_content(signing: SigningSession) -> ClientContent:
    booking = (
        Booking.objects.select_related("client", "tenant")
        .prefetch_related(Prefetch("items", queryset=BookingItem.objects.select_related("service")))
        .get(pk=signing.booking_id)
    )
    day = visit_day(booking)
    salon = salon_values(booking.tenant)
    versions = signing.versions.select_related("template").prefetch_related("template__services")
    forms = []
    for version in versions:
        services = {service.pk for service in version.template.services.all()}
        names = _names(item for item in booking.items.all() if item.service_id in services)
        forms.append(
            ClientForm(
                version,
                names,
                _filled(version.blocks, salon | {"zabieg": ", ".join(names)}),
                previous_form(booking.client, version, day),
            )
        )
    # In the order of the visit.
    order = _names(booking.items.all())
    forms.sort(key=lambda form: order.index(form.treatments[0]) if form.treatments else 0)
    treatments = [name for name in order if any(name in form.treatments for form in forms)]
    return ClientContent(
        booking=booking,
        treatments=treatments,
        common=_filled(signing.common.blocks, salon | {"zabieg": ", ".join(treatments)}),
        forms=forms,
        minor=is_minor(booking.client, day),
    )


def _names(items: Iterable[BookingItem]) -> list[str]:
    return list(dict.fromkeys(item.service.name for item in items))


def questions(forms: Sequence[ClientForm]) -> dict[str, Block]:
    """Every question once, also when two forms ask it."""
    found: dict[str, Block] = {}
    for form in forms:
        for block in form.blocks:
            if block["type"] == BlockType.QUESTION:
                found.setdefault(block["id"], block)
    return found


def required_statements(content: ClientContent, minor: bool) -> tuple[set[str], set[str]]:
    """The statements the client and the guardian have to tick."""
    client, guardian = set(), set()
    for block in content.common:
        if block["type"] != BlockType.STATEMENT or not block["required"]:
            continue
        if block["signer"] == Signer.GUARDIAN:
            if minor:
                guardian.add(block["id"])
        # For a client under 18 this consent is the parent's.
        elif not (minor and block["id"] == HEALTH_CONSENT):
            client.add(block["id"])
    for form in content.forms:
        client |= {
            block["id"]
            for block in form.blocks
            if block["type"] == BlockType.STATEMENT and block["required"]
        }
    return client, guardian


def flags_of(blocks: Iterable[Block], answers: dict[str, dict[str, str]]) -> list[str]:
    """The questions whose answers somebody should read before the treatment."""
    return [
        block["id"]
        for block in blocks
        if block["type"] == BlockType.QUESTION
        and block["flag"] is not None
        and answers[block["id"]]["answer"] in (block["flag"], Answer.UNKNOWN)
    ]


def read_signature(text: str) -> bytes:
    """The PNG from a ``data:`` address or plain base64."""
    encoded = text.removeprefix("data:image/png;base64,")
    if len(encoded) > MAX_SIGNATURE_SIZE * 4 // 3 + 4:
        raise ValidationError(_("The signature is too large. Clear it and sign again."))
    try:
        image = base64.b64decode(encoded, validate=True)
    except binascii.Error, ValueError:
        image = b""
    if not _is_drawing(image):
        raise ValidationError(_("Sign in the field."))
    return image


def _is_drawing(data: bytes) -> bool:
    """A PNG that can be read and is not empty."""
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            if image.width * image.height > MAX_SIGNATURE_PIXELS:
                return False
            bands = image.convert("RGBA").split()
    # Pillow reports broken files with several types of errors.
    except OSError, SyntaxError, ValueError:
        return False
    return any(low != high for low, high in (band.getextrema() for band in bands))


def _check(content: ClientContent, sent: Submission) -> tuple[bool, bytes, bytes | None]:
    """Whether the client is under 18 and the signatures, or a ValidationError by field."""
    problems: dict[str, Any] = {}
    minor = content.minor
    if minor is None:
        if sent.adult is None:
            raise ValidationError({"adult": [_("Say if you are 18 or older.")]})
        minor = not sent.adult
    for_client, for_guardian = required_statements(content, minor)
    needed = _("Tick this statement.")
    if missing := for_client - sent.ticked:
        problems["ticked"] = {block_id: [needed] for block_id in sorted(missing)}
    unanswered = [
        block_id
        for block_id in questions(content.forms)
        if sent.answers.get(block_id, {}).get("answer") not in Answer.values
    ]
    if unanswered:
        problems["answers"] = {block_id: [_("Answer this question.")] for block_id in unanswered}

    def signature(text: str) -> bytes | list[Any]:
        try:
            return read_signature(text)
        except ValidationError as error:
            assert isinstance(error.detail, list)
            return error.detail

    image = signature(sent.signature)
    if isinstance(image, list):
        problems["signature"] = image
    guardian_image: bytes | list[Any] | None = None
    if minor:
        guardian = sent.guardian or GuardianPart("", "", set(), "")
        wrong: dict[str, Any] = {}
        if not guardian.name.strip():
            wrong["name"] = [_("Enter the first and last name.")]
        if guardian.role not in GuardianRole.values:
            wrong["role"] = [_("Say if you are a parent or a legal guardian.")]
        if missing := for_guardian - guardian.ticked:
            wrong["ticked"] = {block_id: [needed] for block_id in sorted(missing)}
        guardian_image = signature(guardian.signature)
        if isinstance(guardian_image, list):
            wrong["signature"] = guardian_image
        if wrong:
            problems["guardian"] = wrong
    if problems:
        raise ValidationError(problems)
    assert isinstance(image, bytes) and not isinstance(guardian_image, list)
    return minor, image, guardian_image


def _digest(content: dict[str, Any], *images: bytes) -> str:
    """SHA-256 of the copy and the signatures, to show later that nothing changed."""
    text = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(text.encode())
    for image in images:
        digest.update(hashlib.sha256(image).digest())
    return digest.hexdigest()


def is_intact(form: SignedForm) -> bool:
    images = [form.signature] + ([form.guardian_signature] if form.guardian_signature else [])
    contents = []
    for image in images:
        with image.open("rb") as file:
            contents.append(file.read())
    return _digest(form.content, *contents) == form.content_hash


def _locked(signing: SigningSession) -> tuple[SigningSession, Booking]:
    # The visit first, as in ``signing.hand_over``: the other order could deadlock with it.
    booking = Booking.objects.select_for_update().get(pk=signing.booking_id)
    return SigningSession.objects.select_for_update().get(pk=signing.pk), booking


def sign(signing: SigningSession, sent: Submission, device: str) -> list[SignedForm]:
    """Saves one form for each template. Everything or nothing: without the consent to store
    health information no answer reaches the database."""
    with transaction.atomic():
        signing, booking = _locked(signing)
        today = tenant_today(signing.tenant)
        removed = booking.client.data_removed_at is not None
        # The visit may be moved or cancelled while the client reads, or her data removed.
        if not signing.is_open or removed or not booking.is_active or visit_day(booking) != today:
            raise SigningClosed
        content = client_content(signing)
        minor, image, guardian_image = _check(content, sent)
        images = [image, *([guardian_image] if guardian_image else [])]
        guardian = sent.guardian if minor else None
        now = timezone.now()
        forms = []
        for form in content.forms:
            copy = _frozen_copy(content, form, sent, guardian)
            saved = SignedForm(
                tenant=signing.tenant,
                signing=signing,
                booking=content.booking,
                client=content.booking.client,
                version=form.version,
                content=copy,
                flags=flags_of(form.blocks, copy["answers"]),
                is_minor=minor,
                guardian_name=guardian.name.strip() if guardian else "",
                guardian_role=guardian.role if guardian else "",
                content_hash=_digest(copy, *images),
                signed_on=today,
                signed_at=now,
                device=device[:300],
                handed_over_by=signing.handed_over_by,
                previous=form.previous if sent.use_previous else None,
            )
            saved.signature.save("", ContentFile(image), save=False)
            if guardian_image:
                saved.guardian_signature.save("", ContentFile(guardian_image), save=False)
            saved.save()
            forms.append(saved)
        signing.status = SigningStatus.SIGNED
        signing.save()
        for saved in forms:
            # Without the queue the PDF is made when somebody opens it, so signing must not fail.
            transaction.on_commit(partial(make_signed_form_pdf.delay, saved.pk), robust=True)
        return forms


def _frozen_copy(
    content: ClientContent, form: ClientForm, sent: Submission, guardian: GuardianPart | None
) -> dict[str, Any]:
    client = content.booking.client
    born = birth_date(client)
    asked = [block["id"] for block in form.blocks if block["type"] == BlockType.QUESTION]
    statements = {
        block["id"]
        for block in [*content.common, *form.blocks]
        if block["type"] == BlockType.STATEMENT
    }
    ticked = sent.ticked | (guardian.ticked if guardian else set())
    return {
        "client": {
            "name": str(client),
            "birth_date": born.isoformat() if born else None,
            # What she answered when the card had no full birth date.
            "said_adult": sent.adult if content.minor is None else None,
        },
        "salon": content.booking.tenant.name,
        "form": {"name": form.version.template.name, "version": form.version.number},
        "treatments": form.treatments,
        "common": content.common,
        "blocks": form.blocks,
        "answers": {
            block_id: {
                "answer": sent.answers[block_id]["answer"],
                "details": (
                    sent.answers[block_id].get("details", "").strip()
                    if sent.answers[block_id]["answer"] == Answer.YES
                    else ""
                ),
            }
            for block_id in asked
        },
        "ticked": sorted(ticked & statements),
    }


@transaction.atomic
def end_without_guardian(signing: SigningSession) -> None:
    """ "Rodzica nie ma ze mną": nothing of the answers is saved, only why there is no form."""
    signing, _booking = _locked(signing)
    if not signing.is_open:
        raise SigningClosed
    signing.status = SigningStatus.NO_GUARDIAN
    signing.save()


# --- Afterwards, by the salon --------------------------------------------------------------------


@transaction.atomic
def void_form(form: SignedForm, user: User, reason: str) -> SignedForm:
    form = SignedForm.objects.select_for_update().get(pk=form.pk)
    if form.voided_at is not None:
        raise ValidationError({"detail": _("This form is already voided.")})
    form.voided_at = timezone.now()
    form.voided_by = user
    form.void_reason = reason
    form.save()
    return form


@transaction.atomic
def decide(form: SignedForm, user: User, decision: str, note: str) -> SignedForm:
    """Whether the treatment can be done after reading the answers. It can be changed later; the
    history keeps the earlier one."""
    form = SignedForm.objects.select_for_update().get(pk=form.pk)
    if form.voided_at is not None:
        raise ValidationError({"detail": _("This form is already voided.")})
    if decision == TreatmentDecision.NOT_DONE and not note:
        raise ValidationError({"note": [_("Write why the treatment is not done.")]})
    form.decision = decision
    form.decision_note = note
    form.decided_by = user
    form.decided_at = timezone.now()
    form.save()
    return form


@on_merge
def move_forms(kept: Client, merged: Client) -> None:
    for form in SignedForm.objects.filter(client=merged):
        form.client = kept
        form.save()
