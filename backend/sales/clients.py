"""Sales seen from the client's side: the card's spend and merging duplicates."""

from decimal import Decimal

from django.db.models import Q, Sum

from clients.merge import on_merge
from clients.models import Client

from .models import Sale, Voucher

ZERO = Decimal(0)


def client_spend(client: Client) -> Decimal:
    """The totals of her sales that are not voided, vouchers she bought included."""
    total = Sale.objects.filter(client=client, is_voided=False).aggregate(total=Sum("total"))
    return total["total"] or ZERO


@on_merge
def move_sales(kept: Client, merged: Client) -> None:
    """The merged client's sales become the kept client's."""
    for sale in Sale.objects.filter(client=merged):
        sale.client = kept
        sale.save()


@on_merge
def move_vouchers(kept: Client, merged: Client) -> None:
    """Vouchers bought by or for the merged client become the kept client's."""
    for voucher in Voucher.objects.filter(Q(buyer=merged) | Q(recipient=merged)):
        if voucher.buyer_id == merged.pk:
            voucher.buyer = kept
        if voucher.recipient_id == merged.pk:
            voucher.recipient = kept
        voucher.save()
