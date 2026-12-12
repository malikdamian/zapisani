"""Gift vouchers (VCH-1, DECISIONS.md "Vouchers"): codes, status, using and restoring them."""

import datetime as dt
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Tenant, User

from .models import SaleItem, SaleItemKind, SalePayment, Voucher, VoucherKind, VoucherStatus

# Eight characters without look-alikes (no 0/O, 1/I/L), easy to read out at the front desk.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
# Paper vouchers keep their own printed codes.
TYPED_CODE = re.compile(r"^[A-Z0-9]{3,20}$")


def normalise_code(text: str) -> str:
    """ "k7p4 m2xq" → "K7P4M2XQ": spaces and dashes are only for reading."""
    return re.sub(r"[\s-]", "", text).upper()


def new_code(tenant: Tenant) -> str:
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        if not Voucher.objects.for_tenant(tenant).filter(code=code).exists():
            return code


def code_problem(tenant: Tenant, code: str) -> str | None:
    """Why a typed code cannot be used for a new voucher; None when it can."""
    if not TYPED_CODE.match(code):
        return _("A voucher code has 3 to 20 letters and digits.")
    if Voucher.objects.for_tenant(tenant).filter(code=code).exists():
        return _("A voucher with the code %(code)s already exists.") % {"code": code}
    return None


def date_text(day: dt.date) -> str:
    return day.strftime("%d.%m.%Y")


def with_status(vouchers: QuerySet[Voucher], status: str, today: dt.date) -> QuerySet[Voucher]:
    """``Voucher.status_on`` as a filter."""
    if status == VoucherStatus.VOIDED:
        return vouchers.filter(is_voided=True)
    vouchers = vouchers.filter(is_voided=False)
    if status == VoucherStatus.USED:
        return vouchers.filter(balance__lte=0)
    vouchers = vouchers.filter(balance__gt=0)
    if status == VoucherStatus.EXPIRED:
        return vouchers.filter(valid_until__lt=today)
    return vouchers.filter(valid_until__gte=today)


def unusable(voucher: Voucher, day: dt.date) -> str | None:
    """Why the voucher cannot pay on ``day``; None when it can."""
    status = voucher.status_on(day)
    if status == VoucherStatus.EXPIRED:
        return _("Voucher %(code)s expired on %(date)s.") % {
            "code": voucher.code,
            "date": date_text(voucher.valid_until),
        }
    if status == VoucherStatus.USED:
        return _("Voucher %(code)s is already used.") % {"code": voucher.code}
    if status == VoucherStatus.VOIDED:
        return _("Voucher %(code)s is voided.") % {"code": voucher.code}
    return None


@dataclass
class VoucherCheck:
    errors: list[str]
    warnings: list[str]


def check_use(voucher: Voucher, amount: Decimal, items: Sequence[SaleItem]) -> VoucherCheck:
    """An amount voucher pays at most its balance. A service voucher pays its service, or with a
    warning another service of the same or lower price, at most that service's price."""
    result = VoucherCheck([], [])
    if any(item.kind == SaleItemKind.VOUCHER for item in items):
        result.errors.append(_("A voucher cannot pay for another voucher."))
        return result
    if voucher.kind == VoucherKind.AMOUNT:
        if amount > voucher.balance:
            result.errors.append(
                _("Voucher %(code)s has only %(balance)s left.")
                % {"code": voucher.code, "balance": f"{voucher.balance:.2f}".replace(".", ",")}
            )
        return result
    services = [item for item in items if item.kind == SaleItemKind.SERVICE and not item.is_free]
    same = [item for item in services if item.service_id == voucher.service_id]
    cheaper = sorted(
        (item for item in services if item.price <= voucher.value),
        key=lambda item: item.price,
        reverse=True,
    )
    candidates = same or cheaper
    match = candidates[0] if candidates else None
    name = voucher.service.name if voucher.service else ""
    if match is None:
        result.errors.append(
            _("Voucher %(code)s is for %(service)s; nothing in this sale can be paid with it.")
            % {"code": voucher.code, "service": name}
        )
        return result
    if not same:
        result.warnings.append(
            _("Voucher %(code)s is for %(service)s; it pays for %(other)s instead.")
            % {"code": voucher.code, "service": name, "other": match.name}
        )
    if amount > match.price:
        result.errors.append(
            _("Voucher %(code)s pays at most %(amount)s here.")
            % {"code": voucher.code, "amount": f"{match.price:.2f}".replace(".", ",")}
        )
    return result


def use(voucher: Voucher, amount: Decimal) -> None:
    """Lowers the balance; a service voucher is used up at once."""
    voucher.balance = (
        Decimal(0) if voucher.kind == VoucherKind.SERVICE else voucher.balance - amount
    )
    voucher.save()


def restore(payment: SalePayment) -> None:
    """Gives back what a voided sale took from its voucher."""
    voucher = Voucher.objects.select_for_update().get(pk=payment.voucher_id or 0)
    if voucher.kind == VoucherKind.SERVICE:
        voucher.balance = voucher.value
    else:
        voucher.balance = min(voucher.value, voucher.balance + payment.amount)
    voucher.save()


def void(voucher: Voucher, user: User, reason: str) -> None:
    voucher.is_voided = True
    voucher.void_reason = reason
    voucher.voided_at = timezone.now()
    voucher.voided_by = user
    voucher.save()


def used_in_active_sales(voucher: Voucher) -> bool:
    return voucher.uses.filter(sale__is_voided=False).exists()


def search(vouchers: QuerySet[Voucher], text: str) -> QuerySet[Voucher]:
    """By code (spaces ignored), or by every word in the buyer's or the recipient's name."""
    code = normalise_code(text)
    if not code:
        return vouchers
    names = Q()
    for word in text.split():
        names &= (
            Q(buyer__first_name__icontains=word)
            | Q(buyer__last_name__icontains=word)
            | Q(recipient_name__icontains=word)
        )
    return vouchers.filter(Q(code__icontains=code) | names)
