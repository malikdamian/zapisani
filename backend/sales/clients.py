"""Sales seen from the client's side: the card's spend and merging duplicates."""

from decimal import Decimal

from django.db.models import Q, QuerySet, Sum

from clients.merge import on_merge
from clients.models import Client
from clients.removal import Person, clear, on_removal

from .models import Package, Sale, SaleMethod, SalePayment, Voucher

ZERO = Decimal(0)


def client_spend(client: Client) -> Decimal:
    """The totals of her sales that are not voided, vouchers and karnety she bought included.
    What a karnet covered is left out: she paid for it when she bought the karnet."""
    sales = Sale.objects.filter(client=client, is_voided=False)
    total: Decimal = sales.aggregate(total=Sum("total"))["total"] or ZERO
    covered = SalePayment.objects.filter(sale__in=sales, method=SaleMethod.PACKAGE)
    return total - (covered.aggregate(total=Sum("amount"))["total"] or ZERO)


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


@on_merge
def move_packages(kept: Client, merged: Client) -> None:
    """The merged client's karnety become the kept client's."""
    for package in Package.objects.filter(client=merged):
        package.client = kept
        package.save()


@on_removal
def clear_sale_notes(person: Person) -> None:
    sales = Sale.objects.filter(Q(client__in=person.ids) | Q(booking__client__in=person.ids))
    clear(sales, note="")
    # Why a sale was voided matters to the accounts, so it goes only when it names her.
    clear_reasons(sales, person)


@on_removal
def clear_voucher_names(person: Person) -> None:
    """Her name on vouchers, also typed on one that is not linked to her."""
    vouchers = Voucher.objects.for_tenant(person.tenant)
    named = {
        pk
        for pk, name in Voucher.history.filter(tenant=person.tenant)
        .exclude(recipient_name="")
        .values_list("id", "recipient_name")
        if person.is_named(name)
    }
    clear(vouchers.filter(Q(recipient__in=person.ids) | Q(pk__in=named)), recipient_name="")
    clear_reasons(vouchers.filter(Q(buyer__in=person.ids) | Q(recipient__in=person.ids)), person)


@on_removal
def clear_package_notes(person: Person) -> None:
    packages = Package.objects.filter(client__in=person.ids)
    clear(packages, note="")
    named = [
        pk
        for pk, reason in packages.exclude(end_reason="").values_list("pk", "end_reason")
        if person.is_mentioned(reason)
    ]
    clear(Package.objects.filter(pk__in=named), end_reason="")


def clear_reasons[M: Sale | Voucher](records: QuerySet[M], person: Person) -> None:
    named = [
        pk
        for pk, reason in records.exclude(void_reason="").values_list("pk", "void_reason")
        if person.is_mentioned(reason)
    ]
    clear(records.model._default_manager.filter(pk__in=named), void_reason="")
