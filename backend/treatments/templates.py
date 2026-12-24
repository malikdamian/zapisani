"""Templates of forms and their versions: drafts, publishing, services and the examples."""

import json
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from rest_framework.exceptions import ValidationError

from core.models import Tenant, User
from messaging.rendering import empty_variables, empty_variables_text
from messaging.templates import messaging_settings
from services.models import Service

from .blocks import Block, check_complete, clean_blocks, texts_of
from .models import FormKind, FormTemplate, FormVersion, TreatmentSettings

EXAMPLES = Path(__file__).parent / "data" / "example-forms.pl.json"


def treatment_settings(tenant: Tenant) -> TreatmentSettings:
    settings, _created = TreatmentSettings.objects.get_or_create(tenant=tenant)
    return settings


def salon_values(tenant: Tenant) -> dict[str, str]:
    """The placeholders that are the same in every form; ``{zabieg}`` depends on the visit."""
    messaging = messaging_settings(tenant)
    years = treatment_settings(tenant).retention_years
    return {
        "salon": tenant.name,
        "adres_salonu": messaging.salon_address,
        "telefon_salonu": messaging.salon_phone,
        "okres_przechowywania": ngettext(
            "%(years)s year from the last visit", "%(years)s years from the last visit", years
        )
        % {"years": years},
    }


def missing_salon_data(tenant: Tenant, blocks: Iterable[Block]) -> list[str]:
    """The placeholders in these blocks that the salon has not filled in. A signed form is frozen,
    so a client must not get one with a gap in the privacy notice."""
    return empty_variables(salon_values(tenant), *texts_of(blocks))


def current_version(template: FormTemplate) -> FormVersion | None:
    """The version in use: the last published one."""
    # In Python, so a list with prefetched versions needs no query per template.
    published = [version for version in template.versions.all() if version.number is not None]
    return max(published, key=lambda version: version.number or 0, default=None)


def versions_in_use(tenant: Tenant, kind: str, services: Iterable[int]) -> dict[int, FormVersion]:
    """The version in use of each service's template of this kind."""
    wanted = set(services)
    templates = (
        FormTemplate.objects.for_tenant(tenant)
        .filter(kind=kind, is_archived=False, services__in=wanted)
        .distinct()
        .prefetch_related("services", "versions__template")
    )
    found: dict[int, FormVersion] = {}
    for template in templates:
        version = current_version(template)
        if version is not None:
            found |= {service.pk: version for service in template.services.all()}
    return {service: version for service, version in found.items() if service in wanted}


def draft_of(template: FormTemplate) -> FormVersion | None:
    return next((version for version in template.versions.all() if version.number is None), None)


def _locked(template: FormTemplate) -> FormTemplate:
    return FormTemplate.objects.select_for_update().get(pk=template.pk)


@transaction.atomic
def save_draft(template: FormTemplate, blocks: object) -> None:
    """Writes the draft of the next version. Going back to the content in use drops the draft."""
    template = _locked(template)
    current, draft = current_version(template), draft_of(template)
    cleaned = clean_blocks(template.kind, blocks, current.blocks if current else None)
    if current is not None and cleaned == current.blocks:
        if draft is not None:
            draft.delete()
        return
    if draft is None:
        draft = FormVersion(tenant=template.tenant, template=template)
    elif draft.blocks == cleaned:
        return
    draft.blocks = cleaned
    draft.save()


@transaction.atomic
def publish(template: FormTemplate, user: User) -> None:
    """The draft becomes the version in use. Forms signed earlier keep theirs."""
    template = _locked(template)
    draft = draft_of(template)
    if draft is None:
        raise ValidationError({"detail": _("There are no changes to approve.")})
    if template.is_archived:
        raise ValidationError({"detail": _("This form is archived.")})
    current = current_version(template)
    try:
        check_complete(template.kind, draft.blocks)
    except ValidationError as error:
        raise ValidationError({"blocks": error.detail}) from None
    if missing := missing_salon_data(template.tenant, draft.blocks):
        raise ValidationError({"detail": empty_variables_text(missing)})
    draft.number = (current.number or 0) + 1 if current else 1
    draft.published_at = timezone.now()
    draft.published_by = user
    draft.save()
    if template.is_example:
        template.is_example = False
        template.save()


def check_services(
    tenant: Tenant, kind: str, services: Collection[Service], template: FormTemplate | None
) -> None:
    """A service has at most one active template of a kind. Locks the services until the end of the
    transaction, so two people cannot give one service two templates."""
    ids = [service.pk for service in services]
    list(Service.objects.for_tenant(tenant).filter(pk__in=ids).order_by("pk").select_for_update())
    others = FormTemplate.objects.for_tenant(tenant).filter(kind=kind, is_archived=False)
    if template is not None:
        others = others.exclude(pk=template.pk)
    taken = [
        f"{service.name} ({other.name})"
        for other in others.filter(services__in=ids).distinct().prefetch_related("services")
        for service in other.services.all()
        if service.pk in ids
    ]
    if taken:
        raise ValidationError(
            {
                "services": [
                    _("These services already have another form: %(names)s.")
                    % {"names": ", ".join(sorted(taken))}
                ]
            }
        )


@transaction.atomic
def load_examples(tenant: Tenant) -> None:
    """Adds the example forms the business does not have yet, as drafts. An example that was
    renamed or archived is not added again, and the salon's own form keeps its name."""
    # One at a time, or two clicks would add the examples twice.
    Tenant.objects.select_for_update().get(pk=tenant.pk)
    data: dict[str, list[dict[str, Any]]] = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    for example in data["templates"]:
        kind, name, key = example["kind"], example["name"], example["key"]
        same = Q(example_key=key) | Q(kind=kind, name__iexact=name, is_archived=False)
        if kind == FormKind.COMMON:
            same |= Q(kind=kind)
        if FormTemplate.objects.for_tenant(tenant).filter(same).exists():
            continue
        template = FormTemplate.objects.create(
            tenant=tenant, kind=kind, name=name, is_example=True, example_key=key
        )
        blocks: list[Block] = clean_blocks(kind, example["blocks"])
        FormVersion.objects.create(tenant=tenant, template=template, blocks=blocks)
