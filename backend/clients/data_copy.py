"""A copy of everything the salon keeps about one client, for her (RODO-1)."""

import datetime as dt
import re

from django.db.models import Q
from django.utils import formats, timezone
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from core.history import DATETIME_FORMAT, display_value
from finance.exports import Cell, Column, Table, header, tables_xlsx

from .models import Client, ClientConsent

CLIENT_FIELDS = (
    "first_name",
    "last_name",
    "phone",
    "email",
    "extra_contact",
    "gender",
    "address",
    "postal_code",
    "city",
    "alert",
    "notes",
    "referral_source",
    "referred_by_text",
    "service_discount_pct",
    "product_discount_pct",
    "external_id",
    "legacy_last_visit_at",
    "online_blocked_at",
    "online_block_reason",
)


def client_copy(client: Client) -> bytes:
    """An XLSX file with a sheet per kind of data."""
    kinds = (
        _data,
        _consents,
        _visits,
        _purchases,
        _vouchers,
        _packages,
        _messages,
        _forms,
        _records,
    )
    return tables_xlsx(kind(client) for kind in kinds)


def has_health_data(client: Client) -> bool:
    from treatments.models import SignedForm, TreatmentRecord

    return (
        SignedForm.objects.filter(client=client).exists()
        or TreatmentRecord.objects.filter(item__booking__client=client).exists()
    )


def _number(value: str) -> str:
    """Settings are stored with a dot and shown with a comma, as in the app."""
    return value.replace(".", ",") if re.fullmatch(r"-?\d+\.\d+", value) else value


def _moment(value: dt.datetime | None) -> str:
    return formats.date_format(timezone.localtime(value), DATETIME_FORMAT) if value else ""


def _table(title: str, columns: list[Column], rows: list[list[Cell]]) -> Table:
    return Table(title, "", columns, rows, totals=[])


def _data(client: Client) -> Table:
    from .exports import birthday

    rows: list[list[Cell]] = [
        [header(Client, name), display_value(Client._meta.get_field(name), client) or ""]  # type: ignore[arg-type]
        for name in CLIENT_FIELDS
    ]
    rows.append([_("Birthday"), birthday(client)])
    rows.append([header(Client, "tags"), ", ".join(tag.name for tag in client.tags.all())])
    rows.append([_("Client since"), _moment(client.created_at)])
    return _table(_("Data"), [Column(_("Field"), width=32), Column(_("Value"), width=60)], rows)


def _consents(client: Client) -> Table:
    names = ("recorded_at", "channel", "purpose", "granted", "source")
    rows: list[list[Cell]] = [
        [
            _moment(consent.recorded_at),
            consent.get_channel_display(),
            consent.get_purpose_display(),
            _("yes") if consent.granted else _("no"),
            consent.get_source_display(),
        ]
        for consent in client.consents.all()
    ]
    return _table(
        _("Consents"), [Column(header(ClientConsent, name), width=24) for name in names], rows
    )


def _visits(client: Client) -> Table:
    # Bookings, sales and messages depend on clients, so they are imported here, not at the top.
    from bookings.models import Booking, BookingItem, BookingStatus

    items = (
        BookingItem.objects.filter(booking__client=client)
        .exclude(booking__status=BookingStatus.DELETED)
        .select_related("booking", "service", "staff_member")
        .prefetch_related("add_ons")
        .order_by("-starts_at", "pk")
    )
    columns = [
        Column(header(BookingItem, "starts_at"), width=18),
        Column(header(BookingItem, "service"), width=32),
        Column(header(BookingItem, "staff_member"), width=24),
        Column(header(BookingItem, "price"), "money"),
        Column(_("Add-ons"), width=32),
        Column(header(Booking, "status"), width=18),
        Column(header(Booking, "note"), width=40),
        Column(header(Booking, "cancel_note"), width=40),
    ]
    rows: list[list[Cell]] = [
        [
            _moment(item.starts_at),
            item.service.name,
            str(item.staff_member),
            item.price,
            ", ".join(
                f"{add_on.name} ({formats.number_format(add_on.price, 2)} zł)"
                for add_on in item.add_ons.all()
            ),
            item.booking.get_status_display(),
            item.booking.note,
            item.booking.cancel_note,
        ]
        for item in items
    ]
    return _table(_("Visits"), columns, rows)


def _purchases(client: Client) -> Table:
    from sales.models import Sale, SaleItem

    items = (
        SaleItem.objects.filter(sale__client=client)
        .select_related("sale", "staff_member")
        .prefetch_related("sale__payments")
        .order_by("-sale__date", "-sale__pk", "position")
    )
    columns = [
        Column(header(Sale, "date"), "date"),
        Column(header(SaleItem, "name"), width=32),
        Column(header(SaleItem, "staff_member"), width=24),
        Column(header(SaleItem, "price"), "money"),
        Column(_("Payment"), width=24),
        Column(header(Sale, "is_voided"), width=14),
        Column(header(Sale, "note"), width=40),
    ]
    rows: list[list[Cell]] = [
        [
            item.sale.date,
            item.name,
            str(item.staff_member or ""),
            item.price,
            ", ".join(payment.get_method_display() for payment in item.sale.payments.all()),
            _("yes") if item.sale.is_voided else _("no"),
            item.sale.note,
        ]
        for item in items
    ]
    return _table(_("Purchases"), columns, rows)


def _vouchers(client: Client) -> Table:
    from sales.models import Voucher

    vouchers = Voucher.objects.filter(Q(buyer=client) | Q(recipient=client)).order_by("pk")
    columns = [
        Column(header(Voucher, "code")),
        Column(header(Voucher, "value"), "money"),
        Column(header(Voucher, "balance"), "money"),
        Column(header(Voucher, "valid_until"), "date"),
        Column(header(Voucher, "recipient_name"), width=32),
    ]
    rows: list[list[Cell]] = [
        [item.code, item.value, item.balance, item.valid_until, item.recipient_name]
        for item in vouchers
    ]
    return _table(_("Vouchers"), columns, rows)


def _packages(client: Client) -> Table:
    from finance.recurring import tenant_today
    from sales.models import Package
    from sales.packages import package_state, with_counts

    today = tenant_today(client.tenant)
    packages = with_counts(Package.objects.filter(client=client)).order_by("pk")
    columns = [
        Column(header(Package, "name"), width=32),
        Column(header(Package, "treatments")),
        Column(_("Treatments left")),
        Column(header(Package, "price"), "money"),
        Column(_("Paid"), "money"),
        Column(header(Package, "valid_until"), "date"),
        Column(_("Status"), width=18),
        Column(header(Package, "note"), width=40),
    ]
    rows: list[list[Cell]] = []
    for package in packages:
        state = package_state(package, today)
        rows.append(
            [
                package.name,
                str(package.treatments),
                str(state.left),
                package.price,
                state.paid,
                package.valid_until,
                str(state.status.label),
                package.note,
            ]
        )
    return _table(_("Karnety"), columns, rows)


def _messages(client: Client) -> Table:
    from messaging.models import Message

    messages = Message.objects.filter(client=client)
    names = ("due_at", "sent_at", "kind", "channel", "status", "recipient", "text")
    columns = [Column(header(Message, name), width=60 if name == "text" else 20) for name in names]
    rows: list[list[Cell]] = [
        [
            _moment(message.due_at),
            _moment(message.sent_at),
            message.get_kind_display(),
            message.get_channel_display(),
            message.get_status_display(),
            message.recipient,
            message.text,
        ]
        for message in messages
    ]
    return _table(_("Messages"), columns, rows)


def _forms(client: Client) -> Table:
    """A row for each question and statement, with the texts the client saw."""
    from treatments.models import SignedForm
    from treatments.signed_forms import Answer

    columns = [
        Column(header(SignedForm, "signed_at"), width=18),
        Column(_("Form"), width=28),
        Column(_("Text"), width=60),
        Column(_("Answer"), width=14),
        Column(_("Details"), width=40),
    ]
    answers = {
        Answer.YES.value: _("yes"),
        Answer.NO.value: _("no"),
        Answer.UNKNOWN.value: _("I don't know"),
    }
    rows: list[list[Cell]] = []
    for form in SignedForm.objects.filter(client=client).order_by("-signed_at", "-pk"):
        content = form.content
        start: list[Cell] = [_moment(form.signed_at), content["form"]["name"]]
        if form.guardian_name:
            rows.append(
                [
                    *start,
                    header(SignedForm, "guardian_name"),
                    "",
                    f"{form.guardian_name} ({form.get_guardian_role_display()})",
                ]
            )
        for block in [*content["common"], *content["blocks"]]:
            if given := content["answers"].get(block["id"]):
                rows.append([*start, block["text"], answers[given["answer"]], given["details"]])
            elif block["id"] in content["ticked"]:
                rows.append([*start, block["text"], _("yes"), ""])
        if form.decision:
            decision = [form.get_decision_display(), form.decision_note]
            rows.append([*start, header(SignedForm, "decision"), *decision])
        if form.voided_at:
            rows.append([*start, header(SignedForm, "voided_at"), "", form.void_reason])
    return _table(_("Consent forms"), columns, rows)


def _records(client: Client) -> Table:
    from treatments.models import TreatmentRecord

    records = (
        TreatmentRecord.objects.filter(item__booking__client=client)
        .select_related("item__service", "item__staff_member")
        .order_by("-item__starts_at", "-pk")
    )
    columns = [
        Column(_("Visit"), width=18),
        Column(_("Service"), width=32),
        Column(_("Person"), width=24),
        Column(header(TreatmentRecord, "values"), width=60),
        Column(header(TreatmentRecord, "products"), width=32),
        Column(header(TreatmentRecord, "reaction"), width=24),
        Column(header(TreatmentRecord, "notes"), width=40),
        Column(header(TreatmentRecord, "next_time"), width=40),
    ]
    rows: list[list[Cell]] = [
        [
            _moment(record.item.starts_at),
            record.item.service.name,
            str(record.item.staff_member),
            "; ".join(
                f"{row['label']}: {' '.join(filter(None, [_number(row['value']), row['unit']]))}"
                for row in record.values
            ),
            record.products,
            record.get_reaction_display(),
            record.notes,
            record.next_time,
        ]
        for record in records
    ]
    return _table(_("Treatment records"), columns, rows)


def copy_file_name(client: Client) -> str:
    return f"{pgettext('file name', 'client-data')}-{client.pk}"
