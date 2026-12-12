from collections.abc import Iterable
from typing import Any

from core.models import User

from .models import Client, ClientConsent, ConsentSource


def record_consents(
    client: Client,
    answers: Iterable[dict[str, Any]],
    *,
    user: User | None,
    source: str = ConsentSource.RECEPTION,
) -> None:
    """Adds a row for each answer that is new or differs from the current one.

    An answer is a dict with ``channel``, ``purpose``, ``granted`` and optionally ``source``.
    """
    current = {(consent.channel, consent.purpose): consent for consent in client.current_consents}
    for answer in answers:
        known = current.get((answer["channel"], answer["purpose"]))
        if known is not None and known.pk is not None and known.granted == answer["granted"]:
            continue
        ClientConsent.objects.create(
            tenant=client.tenant,
            client=client,
            channel=answer["channel"],
            purpose=answer["purpose"],
            granted=answer["granted"],
            source=answer.get("source") or source,
            recorded_by=user,
        )
    # Prefetched consents of the client are out of date now.
    getattr(client, "_prefetched_objects_cache", {}).pop("consents", None)
