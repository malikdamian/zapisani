"""Closing a visit and front-desk sales (CHK-1, DECISIONS.md "Payments", ADR 009).

Saving a sale, completing its visit and writing its revenue entries happen in one transaction.
"""

import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from bookings.models import Booking, BookingItem
from bookings.visits import complete_by_checkout, reopen_after_void
from clients.models import Client
from core.models import Membership, Perm, Tenant
from finance.cash_desk_api import active_closes
from finance.recurring import tenant_today
from services.models import Service, ServiceVatRate
from staff.commission import commission_rate
from staff.models import StaffMember

from .models import Sale, SaleItem, SaleItemKind, SaleMethod, SalePayment, SalesSettings
from .revenue import write_revenue

CENT = Decimal("0.01")
ZERO = Decimal(0)
MAX_PAYMENTS = 2


@dataclass
class ItemInput:
    kind: str
    booking_item: BookingItem | None = None
    service: Service | None = None
    name: str = ""
    staff_member: StaffMember | None = None
    # Required for a price range and for products; otherwise the price list's price.
    list_price: Decimal | None = None
    discount: Decimal = ZERO
    is_free: bool = False
    purchase_cost: Decimal | None = None
    vat_rate: str = ""


@dataclass
class PaymentInput:
    method: str
    amount: Decimal
    cash_received: Decimal | None = None


@dataclass
class SaleInput:
    items: list[ItemInput]
    payments: list[PaymentInput]
    received_by: StaffMember | None = None
    booking: Booking | None = None
    version: int | None = None
    client: Client | None = None
    note: str = ""


@dataclass
class Draft:
    """What the checkout form starts with for a visit."""

    booking: Booking
    items: list[BookingItem]
    service_discount_pct: Decimal
    product_discount_pct: Decimal
    received_by: StaffMember | None


@dataclass
class _Built:
    items: list[SaleItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def sales_settings(tenant: Tenant) -> SalesSettings:
    settings, _created = SalesSettings.objects.get_or_create(tenant=tenant)
    return settings


def amount_text(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",") + " zł"


def own_staff_member(membership: Membership) -> StaffMember | None:
    person: StaffMember | None = getattr(membership, "staff_member", None)
    return person


def visit_day(booking: Booking) -> dt.date:
    first = min(item.starts_at for item in booking.items.all())
    return timezone.localdate(first, timezone=ZoneInfo(booking.tenant.time_zone))


def check_may_close(membership: Membership, booking: Booking) -> None:
    """Closing needs ``cash_desk`` (checked by the view) and the right to the visit's people.
    A visit in the past may be closed: that is when visits are closed."""
    if membership.has_perm(Perm.MANAGE_ALL_BOOKINGS):
        return
    own = own_staff_member(membership)
    people = {item.staff_member_id for item in booking.items.all()}
    if not membership.has_perm(Perm.MANAGE_OWN_BOOKINGS) or own is None or people - {own.pk}:
        raise PermissionDenied(_("You can close only your own visits."))


def draft(membership: Membership, booking: Booking) -> Draft:
    check_may_close(membership, booking)
    client = booking.client
    return Draft(
        booking=booking,
        items=list(booking.items.select_related("service", "staff_member").order_by("position")),
        service_discount_pct=client.service_discount_pct,
        product_discount_pct=client.product_discount_pct,
        received_by=own_staff_member(membership),
    )


def _price_range(low: Decimal, high: Decimal | None) -> str:
    return amount_text(low) if high is None else f"{amount_text(low)}\u2013{amount_text(high)}"


def _service_item(
    entry: ItemInput, visit_items: dict[int, BookingItem], built: _Built
) -> SaleItem | None:
    if entry.booking_item is not None:
        visit_item = visit_items.get(entry.booking_item.pk)
        if visit_item is None:
            built.errors.append(_("A service of another visit cannot be closed here."))
            return None
        service = visit_item.service
        low, high = visit_item.price, visit_item.price_max
        person: StaffMember | None = entry.staff_member or visit_item.staff_member
    else:
        if entry.service is None:
            built.errors.append(_("Choose the service."))
            return None
        service = entry.service
        if service.is_archived:
            built.errors.append(_("%(name)s is archived.") % {"name": service.name})
            return None
        low, high = service.price, service.price_max
        person = entry.staff_member
    if high is None:
        if entry.list_price is not None and entry.list_price != low:
            built.errors.append(
                _("The price of %(name)s is fixed; give a discount instead.")
                % {"name": service.name}
            )
            return None
        list_price = low
    elif entry.list_price is None:
        built.errors.append(
            _("Enter the final price of %(name)s: the price list gives %(range)s.")
            % {"name": service.name, "range": _price_range(low, high)}
        )
        return None
    else:
        list_price = entry.list_price
        if not low <= list_price <= high:
            built.warnings.append(
                _("The price of %(name)s is outside its range %(range)s.")
                % {"name": service.name, "range": _price_range(low, high)}
            )
    return SaleItem(
        kind=SaleItemKind.SERVICE,
        booking_item=entry.booking_item,
        service=service,
        name=service.name,
        staff_member=person,
        list_price=list_price,
        vat_rate=service.vat_rate,
    )


def _product_item(entry: ItemInput, built: _Built) -> SaleItem | None:
    name = entry.name.strip()
    if not name:
        built.errors.append(_("Enter the name of the product."))
        return None
    if entry.list_price is None:
        built.errors.append(_("Enter the price of %(name)s.") % {"name": name})
        return None
    return SaleItem(
        kind=SaleItemKind.PRODUCT,
        name=name,
        staff_member=entry.staff_member,
        list_price=entry.list_price,
        purchase_cost=entry.purchase_cost,
        vat_rate=entry.vat_rate or ServiceVatRate.RATE_23,
    )


def _add_commission(item: SaleItem, performed_on: dt.date, settings: SalesSettings) -> None:
    """Service items only (products earn none for now); a free one only with the setting, on
    its list price. The rate is the person's rate valid on the visit's day."""
    if item.kind != SaleItemKind.SERVICE or item.staff_member is None or item.service is None:
        return
    if item.is_free and not settings.free_items_earn_commission:
        return
    base = item.list_price if item.is_free else item.price
    item.commission_rate = commission_rate(item.staff_member, item.service, performed_on)
    item.commission_amount = (base * item.commission_rate / 100).quantize(
        CENT, rounding=ROUND_HALF_UP
    )


def _build_items(
    data: SaleInput, booking: Booking | None, performed_on: dt.date, settings: SalesSettings
) -> _Built:
    built = _Built()
    visit_items = (
        {item.pk: item for item in booking.items.select_related("service", "staff_member")}
        if booking is not None
        else {}
    )
    used: set[int] = set()
    for entry in data.items:
        if entry.booking_item is not None:
            if entry.booking_item.pk in used:
                built.errors.append(_("A service of the visit is in the checkout twice."))
                continue
            used.add(entry.booking_item.pk)
        if entry.kind == SaleItemKind.SERVICE:
            item = _service_item(entry, visit_items, built)
        elif entry.kind == SaleItemKind.PRODUCT:
            item = _product_item(entry, built)
        else:
            built.errors.append(_("This item cannot be sold here."))
            continue
        if item is None:
            continue
        item.is_free = entry.is_free
        item.discount = item.list_price if entry.is_free else entry.discount
        if item.discount > item.list_price:
            built.errors.append(
                _("The discount on %(name)s is larger than its price.") % {"name": item.name}
            )
            continue
        item.price = item.list_price - item.discount
        _add_commission(item, performed_on, settings)
        built.items.append(item)
    missing = [item.service.name for pk, item in visit_items.items() if pk not in used]
    if missing:
        built.errors.append(
            _(
                "Every service of the visit must be in the checkout (mark it free if it costs "
                "nothing): %(names)s."
            )
            % {"names": ", ".join(missing)}
        )
    if not data.items:
        built.errors.append(_("Add at least one item."))
    return built


def _check_payments(payments: list[PaymentInput], total: Decimal) -> None:
    errors: list[str] = []
    if total == 0 and payments:
        errors.append(_("There is nothing to pay."))
    if total > 0 and not payments:
        errors.append(_("Choose how the client pays."))
    if any(payment.method == SaleMethod.VOUCHER for payment in payments):
        errors.append(_("Paying with a voucher comes with the Vouchers module."))
    if len(payments) > MAX_PAYMENTS:
        errors.append(_("A sale can be paid with at most two methods."))
    if len({payment.method for payment in payments}) != len(payments):
        errors.append(_("Choose two different payment methods."))
    paid = sum((payment.amount for payment in payments), ZERO)
    if payments and paid != total:
        errors.append(
            _("The payments add up to %(paid)s, but the total is %(total)s.")
            % {"paid": amount_text(paid), "total": amount_text(total)}
        )
    for payment in payments:
        if payment.cash_received is None:
            continue
        if payment.method != SaleMethod.CASH:
            errors.append(_("Cash received can be given only for a cash payment."))
        elif payment.cash_received < payment.amount:
            errors.append(_("The cash received is less than the cash to pay."))
    if errors:
        raise ValidationError({"payments": errors})


def _check_day_open(tenant: Tenant, day: dt.date) -> None:
    if active_closes(tenant).filter(date=day).exists():
        raise ValidationError(
            {"date": [_("This day is closed in Kasa. Reopen it first to change its money.")]}
        )


def _check_received_by(person: StaffMember | None) -> None:
    if person is not None and not person.is_active:
        raise ValidationError({"received_by": [_("This person is no longer active.")]})


def create_sale(
    membership: Membership,
    data: SaleInput,
    accept_warnings: bool = False,
    on_date: dt.date | None = None,
) -> Sale:
    """Saves a checkout of ``data.booking`` (completing it) or a front-desk sale.

    The sale is dated today unless ``on_date`` is given (closing past visits in bulk). Raises
    ``VersionConflict`` when the visit changed after ``data.version``.
    """
    tenant = membership.tenant
    booking = data.booking
    if booking is not None:
        check_may_close(membership, booking)
        if data.version is None:
            raise ValidationError({"version": [_("Send the version of the visit.")]})
    _check_received_by(data.received_by)
    day = on_date or tenant_today(tenant)
    performed_on = visit_day(booking) if booking is not None else day
    built = _build_items(data, booking, performed_on, sales_settings(tenant))
    if built.errors:
        raise ValidationError({"items": built.errors})
    if built.warnings and not accept_warnings:
        raise ValidationError({"warnings": built.warnings})
    total = sum((item.price for item in built.items), ZERO)
    _check_payments(data.payments, total)
    with transaction.atomic():
        _check_day_open(tenant, day)
        if booking is not None and data.version is not None:
            booking = complete_by_checkout(booking, data.version, membership.user)
        sale = Sale.objects.create(
            tenant=tenant,
            booking=booking,
            client=booking.client if booking is not None else data.client,
            date=day,
            performed_on=performed_on,
            received_by=data.received_by,
            total=total,
            note=data.note,
            created_by=membership.user,
        )
        for position, item in enumerate(built.items):
            item.tenant, item.sale, item.position = tenant, sale, position
            item.save()
        for position, payment in enumerate(data.payments):
            SalePayment.objects.create(
                tenant=tenant,
                sale=sale,
                position=position,
                method=payment.method,
                amount=payment.amount,
                cash_received=payment.cash_received,
            )
        write_revenue(sale)
    return sale


def void_sale(membership: Membership, sale: Sale, reason: str) -> Sale:
    """Voids the sale (``correct_bookings``): its revenue entries are archived and its visit
    is open again, so it can be closed anew."""
    with transaction.atomic():
        sale = Sale.objects.select_for_update().get(pk=sale.pk)
        if sale.is_voided:
            raise ValidationError({"sale": [_("This sale is already voided.")]})
        _check_day_open(sale.tenant, sale.date)
        for entry in sale.revenue_entries.filter(is_archived=False):
            entry.is_archived = True
            entry.save()
        sale.is_voided = True
        sale.void_reason = reason
        sale.voided_at = timezone.now()
        sale.voided_by = membership.user
        sale.save()
        if sale.booking is not None:
            reopen_after_void(sale.booking, membership.user)
    return sale
