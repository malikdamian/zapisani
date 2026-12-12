"""Sales seen from the client's side: the card's spend and merging duplicates."""

from decimal import Decimal

from django.db.models import Sum

from clients.merge import on_merge
from clients.models import Client

from .models import Sale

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
