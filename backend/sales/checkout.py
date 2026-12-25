"""Closing a visit and front-desk sales (CHK-1, DECISIONS.md "Payments", ADR 009).

Saving a sale, completing its visit and writing its revenue entries happen in one transaction.
"""

import datetime as dt
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from bookings.models import Booking, BookingItem, BookingItemAddOn
from bookings.visits import complete_by_checkout, reopen_after_void, visit_day
from clients.models import Client
from core.models import Membership, Perm, Tenant
from finance.cash_desk_api import active_closes
from finance.recurring import add_months, tenant_today
from messaging.after_visit import cancel_after_visit, checkout_thanks, skip_after_visit
from messaging.care_visits import cancel_after_care, checkout_care, skip_after_care
from payroll.locks import check_pay_open
from services.models import AddOn, Service, ServiceVatRate
from staff.commission import commission_rate
from staff.models import StaffMember

from .models import (
    WORK_KINDS,
    Package,
    PackageOffer,
    Sale,
    SaleItem,
    SaleItemKind,
    SaleMethod,
    SalePayment,
    SalesSettings,
    Voucher,
    VoucherKind,
)
from .package_checkout import PackageDesk, void_packages
from .packages import CountedPackages, open_packages
from .revenue import write_revenue
from .vouchers import (
    check_use,
    code_problem,
    new_code,
    normalise_code,
    restore,
    unusable,
    use,
    used_in_active_sales,
)
from .vouchers import void as void_voucher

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
    # Required for a price range and for products; a service without it keeps the visit's or
    # the price list's price. Any other price is allowed (FIX-3).
    list_price: Decimal | None = None
    discount: Decimal = ZERO
    is_free: bool = False
    purchase_cost: Decimal | None = None
    vat_rate: str = ""
    # A voucher sold: an optional typed code, its validity and for whom it is.
    voucher_code: str = ""
    valid_until: dt.date | None = None
    recipient_name: str = ""
    recipient: Client | None = None
    # A karnet: a new one of a kind (its terms may be changed) or an instalment for one she has.
    # The list price is the amount paid now; empty means everything that is owed.
    package_offer: PackageOffer | None = None
    package: Package | None = None
    treatments: int | None = None
    package_price: Decimal | None = None
    # An add-on of the visit, or one from the list that the client chose during the visit; then
    # ``booking_item`` is the service it is added to.
    booking_add_on: BookingItemAddOn | None = None
    add_on: AddOn | None = None


@dataclass
class PaymentInput:
    method: str
    # Empty only for a karnet: the value of the treatment is counted here.
    amount: Decimal = ZERO
    cash_received: Decimal | None = None
    voucher_code: str = ""
    # A karnet pays for one item, given by its index in the checkout. It is one the client has, or
    # the one sold by the item with the index ``package_item``.
    item: int | None = None
    package: Package | None = None
    package_item: int | None = None


@dataclass
class SaleInput:
    items: list[ItemInput]
    payments: list[PaymentInput]
    received_by: StaffMember | None = None
    booking: Booking | None = None
    version: int | None = None
    client: Client | None = None
    note: str = ""
    # Add-ons of the visit that were not done: they are taken off it.
    removed_add_ons: list[BookingItemAddOn] = field(default_factory=list)
    # "Wyślij podziękowanie": unticked, the visit gets no message after the visit.
    send_after_visit: bool = True
    # "Wyślij zalecenia po zabiegu": unticked, the client gets no after-care.
    send_care: bool = True


@dataclass
class Draft:
    """What the checkout form starts with for a visit."""

    booking: Booking
    items: list[BookingItem]
    service_discount_pct: Decimal
    product_discount_pct: Decimal
    received_by: StaffMember | None
    send_after_visit: bool  # whether to show "Wyślij podziękowanie"
    after_visit_problem: str  # why the client will not get it; empty when she will
    after_visit_at: dt.datetime | None  # when it goes if the visit is closed now
    after_visit_at_with_care: dt.datetime | None  # the same when after-care goes too
    send_care: bool  # whether to show "Wyślij zalecenia po zabiegu"
    care_problem: str
    packages: CountedPackages  # what can pay for the visit or is not paid in full
    day: dt.date  # the day of the visit


@dataclass
class _Built:
    items: list[SaleItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Vouchers sold, saved with the sale and linked to their items.
    sold: list[tuple[SaleItem, Voucher]] = field(default_factory=list)
    # The vouchers that pay, by the index of their payment.
    used: dict[int, Voucher] = field(default_factory=dict)
    # Add-ons chosen at checkout, saved on the visit and linked to their items.
    new_add_ons: list[tuple[SaleItem, BookingItemAddOn]] = field(default_factory=list)


def sales_settings(tenant: Tenant) -> SalesSettings:
    settings, _created = SalesSettings.objects.get_or_create(tenant=tenant)
    return settings


def amount_text(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",") + " zł"


def own_staff_member(membership: Membership) -> StaffMember | None:
    person: StaffMember | None = getattr(membership, "staff_member", None)
    return person


def check_may_close(membership: Membership, booking: Booking) -> None:
    """Closing needs ``close_visits`` (checked by the view) and the right to the visit's people.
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
    day = visit_day(booking)
    thanks, care = checkout_thanks(booking), checkout_care(booking)
    return Draft(
        booking=booking,
        items=list(
            booking.items.select_related("service", "staff_member")
            .prefetch_related("add_ons__add_on")
            .order_by("position")
        ),
        service_discount_pct=client.service_discount_pct,
        product_discount_pct=client.product_discount_pct,
        received_by=own_staff_member(membership),
        send_after_visit=thanks.offered,
        after_visit_problem=thanks.problem,
        after_visit_at=thanks.due_at,
        after_visit_at_with_care=thanks.due_at_with_care,
        send_care=care.offered,
        care_problem=care.problem,
        packages=open_packages(client, day).select_related("client").prefetch_related("services"),
        day=day,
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
    if entry.list_price is not None:
        # The form shows "w cenniku: X zł" next to another price; the price itself is allowed.
        list_price = entry.list_price
    elif high is None:
        list_price = low
    else:
        built.errors.append(
            _("Enter the final price of %(name)s: the price list gives %(range)s.")
            % {"name": service.name, "range": _price_range(low, high)}
        )
        return None
    return SaleItem(
        kind=SaleItemKind.SERVICE,
        booking_item=entry.booking_item,
        service=service,
        name=service.name,
        staff_member=person,
        list_price=list_price,
        vat_rate=service.vat_rate,
    )


def _visit_add_on(
    entry: ItemInput, visit_items: dict[int, BookingItem], built: _Built
) -> BookingItemAddOn | None:
    """The add-on the item is for: one of the visit, or a new one for one of its services. The
    time of the visit is over or agreed, so a new one adds no minutes."""
    if entry.booking_add_on is not None:
        if entry.booking_add_on.booking_item_id not in visit_items:
            built.errors.append(_("An add-on of another visit cannot be closed here."))
            return None
        return entry.booking_add_on
    item = visit_items.get(entry.booking_item.pk) if entry.booking_item is not None else None
    if entry.add_on is None or item is None:
        built.errors.append(_("Choose the add-on and the service of the visit it belongs to."))
        return None
    add_on = entry.add_on
    if add_on.is_archived:
        built.errors.append(_("%(name)s is archived.") % {"name": add_on.name})
    elif not add_on.services.filter(pk=item.service_id).exists():
        built.errors.append(
            _("%(name)s does not fit %(service)s.")
            % {"name": add_on.name, "service": item.service.name}
        )
    elif any(
        other.add_on_id == add_on.pk
        for other in (*item.add_ons.all(), *(new for _item, new in built.new_add_ons))
        if other.booking_item_id == item.pk
    ):
        built.errors.append(_("%(name)s is on the list twice.") % {"name": add_on.name})
    else:
        price = add_on.price if entry.list_price is None else entry.list_price
        return BookingItemAddOn(
            tenant=item.tenant, booking_item=item, add_on=add_on, name=add_on.name, price=price
        )
    return None


def _add_on_item(
    entry: ItemInput,
    visit_items: dict[int, BookingItem],
    people: dict[int, StaffMember],
    built: _Built,
) -> SaleItem | None:
    add_on = _visit_add_on(entry, visit_items, built)
    if add_on is None:
        return None
    visit_item = visit_items[add_on.booking_item_id]
    item = SaleItem(
        kind=SaleItemKind.ADDON,
        service=visit_item.service,
        name=add_on.name,
        staff_member=people.get(visit_item.pk, visit_item.staff_member),
        list_price=add_on.price if entry.list_price is None else entry.list_price,
        vat_rate=add_on.add_on.vat_rate,
    )
    if add_on.pk is None:
        built.new_add_ons.append((item, add_on))
    else:
        item.booking_add_on = add_on
    return item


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


def _voucher_item(
    entry: ItemInput, built: _Built, tenant: Tenant, day: dt.date, settings: SalesSettings
) -> SaleItem | None:
    """A voucher sold at its value (no discount). It gets a new code unless one is typed."""
    service = entry.service
    if service is not None and service.is_archived:
        built.errors.append(_("%(name)s is archived.") % {"name": service.name})
        return None
    value = entry.list_price
    if value is None and service is not None and service.price_max is None:
        value = service.price
    if value is None or value <= 0:
        built.errors.append(_("Enter the value of the voucher."))
        return None
    if entry.discount or entry.is_free:
        built.errors.append(_("A voucher is sold at its value, without a discount."))
        return None
    code = normalise_code(entry.voucher_code)
    taken = {voucher.code for _item, voucher in built.sold}
    problem = code_problem(tenant, code) if code else None
    if problem or (code and code in taken):
        built.errors.append(problem or _("Two vouchers in one sale cannot share a code."))
        return None
    recipient_name = entry.recipient_name.strip() or (
        str(entry.recipient) if entry.recipient else ""
    )
    # A name to find the voucher by at checkout, as nobody remembers its code (FIX-4).
    if len(recipient_name.split()) < 2:
        built.errors.append(_("Enter the first and last name of the person the voucher is for."))
        return None
    valid_until = entry.valid_until or add_months(day, settings.voucher_validity_months)
    if valid_until < day:
        built.errors.append(_("A new voucher must be valid at least until today."))
        return None
    name = (
        _("Voucher: %(service)s") % {"service": service.name}
        if service is not None
        else _("Voucher for %(amount)s") % {"amount": amount_text(value)}
    )
    item = SaleItem(kind=SaleItemKind.VOUCHER, service=service, name=name, list_price=value)
    voucher = Voucher(
        kind=VoucherKind.SERVICE if service is not None else VoucherKind.AMOUNT,
        code=code,
        value=value,
        balance=value,
        service=service,
        valid_until=valid_until,
        recipient_name=recipient_name,
        recipient=entry.recipient,
    )
    built.sold.append((item, voucher))
    return item


def _check_vouchers(
    tenant: Tenant,
    payments: list[PaymentInput],
    items: list[SaleItem],
    built: _Built,
    day: dt.date,
) -> None:
    """Finds the vouchers that pay and checks what each may pay (``vouchers.check_use``).
    ``items`` are those no karnet covers."""
    errors: list[str] = []
    for index, payment in enumerate(payments):
        if payment.method != SaleMethod.VOUCHER:
            continue
        code = normalise_code(payment.voucher_code)
        voucher = (
            Voucher.objects.for_tenant(tenant).select_related("service").filter(code=code).first()
            if code
            else None
        )
        if voucher is None:
            errors.append(_("There is no voucher with the code %(code)s.") % {"code": code or "-"})
            continue
        problem = unusable(voucher, day)
        if problem:
            errors.append(problem)
            continue
        found = check_use(voucher, payment.amount, items)
        errors.extend(found.errors)
        built.warnings.extend(found.warnings)
        built.used[index] = voucher
    if errors:
        raise ValidationError({"payments": errors})


def _add_commission(item: SaleItem, performed_on: dt.date, settings: SalesSettings) -> None:
    """Services and their add-ons only (products earn none for now); a free one only with the
    setting, on its list price. The rate is the person's rate for the service, valid on the
    visit's day."""
    if item.kind not in WORK_KINDS or item.staff_member is None or item.service is None:
        return
    if item.is_free and not settings.free_items_earn_commission:
        return
    base = item.list_price if item.is_free else item.price
    item.commission_rate = commission_rate(item.staff_member, item.service, performed_on)
    item.commission_amount = (base * item.commission_rate / 100).quantize(
        CENT, rounding=ROUND_HALF_UP
    )


def _build_items(
    data: SaleInput,
    booking: Booking | None,
    performed_on: dt.date,
    settings: SalesSettings,
    tenant: Tenant,
    day: dt.date,
    desk: PackageDesk,
) -> _Built:
    built = _Built(errors=list(desk.item_errors))
    visit_items = (
        {
            item.pk: item
            for item in booking.items.select_related("service", "staff_member").prefetch_related(
                "add_ons"
            )
        }
        if booking is not None
        else {}
    )
    # Who did each service, also when that was changed at checkout: they did its add-ons too.
    people = {
        entry.booking_item.pk: entry.staff_member
        for entry in data.items
        if entry.kind == SaleItemKind.SERVICE and entry.booking_item and entry.staff_member
    }
    used: set[int] = set()
    for index, entry in enumerate(data.items):
        if index in desk.uses:
            entry = replace(entry, list_price=desk.uses[index].value)
        if entry.kind != SaleItemKind.ADDON and entry.booking_item is not None:
            if entry.booking_item.pk in used:
                built.errors.append(_("A service of the visit is in the checkout twice."))
                continue
            used.add(entry.booking_item.pk)
        if entry.kind == SaleItemKind.SERVICE:
            item = _service_item(entry, visit_items, built)
        elif entry.kind == SaleItemKind.VOUCHER:
            item = _voucher_item(entry, built, tenant, day, settings)
        elif entry.kind == SaleItemKind.PRODUCT:
            item = _product_item(entry, built)
        elif entry.kind == SaleItemKind.ADDON:
            item = _add_on_item(entry, visit_items, people, built)
        else:
            item = desk.sold[index].item if index in desk.sold else None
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
    _check_add_ons(data, visit_items, built)
    if not data.items:
        built.errors.append(_("Add at least one item."))
    return built


def _check_add_ons(data: SaleInput, visit_items: dict[int, BookingItem], built: _Built) -> None:
    """Every add-on of the visit is either in the checkout once or removed."""
    names = {
        add_on.pk: add_on.name for item in visit_items.values() for add_on in item.add_ons.all()
    }
    removed = [add_on.pk for add_on in data.removed_add_ons]
    chosen = [entry.booking_add_on.pk for entry in data.items if entry.booking_add_on] + removed
    if any(pk not in names for pk in removed):
        built.errors.append(_("An add-on of another visit cannot be removed here."))
    if len(set(chosen)) != len(chosen):
        built.errors.append(_("An add-on of the visit is in the checkout twice."))
    missing = [name for pk, name in names.items() if pk not in chosen]
    if missing:
        built.errors.append(
            _("Every add-on of the visit must be in the checkout or removed from it: %(names)s.")
            % {"names": ", ".join(missing)}
        )


def _check_payments(payments: list[PaymentInput], total: Decimal) -> None:
    """The payments other than karnety, which must cover what no karnet covers."""
    errors: list[str] = []
    if total == 0 and payments:
        errors.append(_("There is nothing to pay."))
    if total > 0 and not payments:
        errors.append(_("Choose how the client pays."))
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


def check_day_open(tenant: Tenant, day: dt.date) -> None:
    if active_closes(tenant).filter(date=day).exists():
        raise ValidationError(
            {"date": [_("This day is closed in Kasa. Reopen it first to change its money.")]}
        )


def _check_received_by(person: StaffMember | None) -> None:
    if person is not None and not person.is_active:
        raise ValidationError({"received_by": [_("This person is no longer active.")]})


def _take_from_voucher(voucher: Voucher | None, amount: Decimal, day: dt.date) -> Voucher | None:
    """Locks the voucher and lowers its balance. Checked again under the lock, because two
    sales may use the same voucher at once."""
    if voucher is None:
        return None
    locked = Voucher.objects.select_for_update().get(pk=voucher.pk)
    problem = unusable(locked, day)
    if problem is None and locked.kind == VoucherKind.AMOUNT and amount > locked.balance:
        problem = _("Voucher %(code)s has only %(balance)s left.") % {
            "code": locked.code,
            "balance": f"{locked.balance:.2f}".replace(".", ","),
        }
    if problem:
        raise ValidationError({"payments": [problem]})
    use(locked, amount)
    return locked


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
    client = booking.client if booking is not None else data.client
    payments = [payment for payment in data.payments if payment.method != SaleMethod.PACKAGE]
    with transaction.atomic():
        desk = PackageDesk(client, day, performed_on, data.items, data.payments)
        # A karnet that cannot be sold cannot be used either: say why it cannot be sold.
        if desk.payment_errors and not desk.item_errors:
            raise ValidationError({"payments": desk.payment_errors})
        built = _build_items(data, booking, performed_on, sales_settings(tenant), tenant, day, desk)
        if built.errors:
            raise ValidationError({"items": built.errors})
        total = sum((item.price for item in built.items), ZERO)
        _check_payments(payments, total - desk.covered_total)
        payable = [item for index, item in enumerate(built.items) if index not in desk.uses]
        _check_vouchers(tenant, payments, payable, built, day)
        if built.warnings and not accept_warnings:
            raise ValidationError({"warnings": built.warnings})
        check_day_open(tenant, day)
        check_pay_open(tenant, performed_on)
        if booking is not None and data.version is not None:
            booking = complete_by_checkout(booking, data.version, membership.user)
            for add_on in data.removed_add_ons:
                add_on.delete()
            for item, add_on in built.new_add_ons:
                add_on.save()
                item.booking_add_on = add_on
        sale = Sale.objects.create(
            tenant=tenant,
            booking=booking,
            client=client,
            date=day,
            performed_on=performed_on,
            received_by=data.received_by,
            total=total,
            note=data.note,
            created_by=membership.user,
        )
        desk.save_sold(sale, membership.user)
        sold = {id(item): voucher for item, voucher in built.sold}
        for position, item in enumerate(built.items):
            voucher = sold.get(id(item))
            if voucher is not None:
                voucher.tenant, voucher.sale, voucher.buyer = tenant, sale, sale.client
                voucher.code = voucher.code or new_code(tenant)
                voucher.created_by = membership.user
                voucher.save()
                item.voucher = voucher
            item.tenant, item.sale, item.position = tenant, sale, position
            item.save()
        by_karnet = desk.save_uses(sale, built.items, membership.user)
        for index, payment in enumerate(payments):
            used = _take_from_voucher(built.used.get(index), payment.amount, day)
            SalePayment.objects.create(
                tenant=tenant,
                sale=sale,
                position=by_karnet + index,
                method=payment.method,
                amount=payment.amount,
                cash_received=payment.cash_received,
                voucher=used,
            )
        write_revenue(sale)
        if booking is not None and not data.send_after_visit and checkout_thanks(booking).offered:
            skip_after_visit(booking, membership.user, _("Unticked at checkout."))
        if booking is not None and not data.send_care:
            skip_after_care(booking, membership.user)
    return sale


def void_sale(membership: Membership, sale: Sale, reason: str) -> Sale:
    """Voids the sale (``correct_bookings``): its revenue entries are archived, the vouchers it
    used get their balance back and the karnety their treatments, a voucher or karnet it sold is
    voided or ended (only if unused) and its visit is open again, so it can be closed anew."""
    with transaction.atomic():
        sale = Sale.objects.select_for_update().get(pk=sale.pk)
        if sale.is_voided:
            raise ValidationError({"sale": [_("This sale is already voided.")]})
        check_day_open(sale.tenant, sale.date)
        check_pay_open(sale.tenant, sale.performed_on)
        void_packages(sale, membership.user, reason)
        for voucher in Voucher.objects.select_for_update().filter(sale=sale):
            if used_in_active_sales(voucher):
                raise ValidationError(
                    {
                        "sale": [
                            _("Voucher %(code)s sold in this sale was already used.")
                            % {"code": voucher.code}
                        ]
                    }
                )
            void_voucher(voucher, membership.user, reason)
        for payment in sale.payments.filter(method=SaleMethod.VOUCHER):
            restore(payment)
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
            cancel_after_visit(sale.booking)
            cancel_after_care(sale.booking)
    return sale
