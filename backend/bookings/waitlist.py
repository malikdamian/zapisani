"""The waitlist (WL-1, DECISIONS.md "Waitlist"): changing entries and booking from the list."""

from collections.abc import Iterable

from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from clients.merge import on_merge
from clients.models import Client
from clients.removal import Person, clear, on_removal
from core.models import Membership, Perm, Tenant

from .models import Booking, WaitlistEntry, WaitlistStatus

# How long an entry waits when no dates are given.
DEFAULT_DAYS = 28


def uses_waitlist(membership: Membership) -> bool:
    """Whoever books visits, her own or everyone's, uses the whole list."""
    return membership.has_perm(Perm.MANAGE_OWN_BOOKINGS) or membership.has_perm(
        Perm.MANAGE_ALL_BOOKINGS
    )


def lock_waiting(entry: WaitlistEntry, field: str = "status") -> WaitlistEntry:
    """The entry locked for a change; call it in a transaction. A change made from an older
    copy could put an entry that has just been booked back on the list."""
    locked = WaitlistEntry.objects.select_for_update().get(pk=entry.pk)
    if locked.status != WaitlistStatus.WAITING:
        raise ValidationError({field: [_("This client is no longer on the waitlist.")]})
    return locked


def close(entry: WaitlistEntry) -> None:
    entry = lock_waiting(entry)
    entry.status = WaitlistStatus.CLOSED
    entry.save()


def close_many(tenant: Tenant, ids: Iterable[int]) -> None:
    """Takes all of the entries off the list, or none; call it in a transaction."""
    wanted = set(ids)
    entries = list(
        WaitlistEntry.objects.for_tenant(tenant)
        .filter(pk__in=wanted, status=WaitlistStatus.WAITING)
        .order_by("pk")
        .select_for_update()
    )
    if len(entries) != len(wanted):
        raise ValidationError(
            {"ids": [_("Some of these clients are no longer on the waitlist. Refresh the list.")]}
        )
    for entry in entries:
        entry.status = WaitlistStatus.CLOSED
        entry.save()


def check_bookable(entry: WaitlistEntry, client: Client) -> None:
    if entry.client_id != client.pk:
        raise ValidationError({"waitlist_entry": [_("This entry is of another client.")]})
    if entry.status != WaitlistStatus.WAITING:
        raise ValidationError({"waitlist_entry": [_("This client is no longer on the waitlist.")]})


def mark_booked(entry: WaitlistEntry, booking: Booking) -> None:
    """Takes the client off the list in the transaction that saves her visit."""
    entry = lock_waiting(entry, "waitlist_entry")
    entry.status = WaitlistStatus.BOOKED
    entry.booking = booking
    entry.save()


@on_merge
def move_waitlist_entries(kept: Client, merged: Client) -> None:
    """The merged client's waitlist entries become the kept client's."""
    for entry in WaitlistEntry.objects.filter(client=merged):
        entry.client = kept
        entry.save()


@on_removal
def clear_waitlist_entries(person: Person) -> None:
    entries = WaitlistEntry.objects.filter(client__in=person.ids)
    for entry in entries.filter(status=WaitlistStatus.WAITING):
        entry.status = WaitlistStatus.CLOSED
        entry.save()
    clear(entries, note="")
