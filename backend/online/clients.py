"""The remembered phones of a client whose card is merged or whose data is removed (ADR 017)."""

from django.db.models import Q

from clients.merge import on_merge
from clients.models import Client
from clients.removal import Person, on_removal

from .models import PhoneCheck, RememberedPhone


@on_merge
def move_phones(kept: Client, merged: Client) -> None:
    RememberedPhone.objects.filter(client=merged).update(client=kept)


@on_removal
def forget_phones(person: Person) -> None:
    RememberedPhone.objects.filter(tenant=person.tenant).filter(
        # A phone that only proved its number has no card yet.
        Q(client__in=person.ids) | Q(client__isnull=True, phone__in=person.contacts)
    ).delete()
    PhoneCheck.objects.filter(tenant=person.tenant, phone__in=person.contacts).delete()
