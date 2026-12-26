"""Raporty (REP-1): people, services and payments with VAT, their files and permissions."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from bookings.models import Booking, BookingStatus
from core.models import Perm, Role
from sales.models import Sale, SaleItem, SalePayment, Voucher
from sales.tests.conftest import at, visit
from services.models import ServiceCategory
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

PEOPLE = reverse("report-people")
SERVICES = reverse("report-services")
PAYMENTS = reverse("report-payments")
SOURCES = reverse("report-sources")
EXPORT = reverse("report-export")
NOVEMBER = {"period": "month", "date": "2026-11-15"}


def voucher_for(record, value):
    return Voucher.objects.create(
        tenant=record.tenant,
        code=f"V{Voucher.objects.count() + 1:07}",
        value=Decimal(value),
        balance=Decimal(value),
        valid_until=record.date + dt.timedelta(days=365),
    )


def sale(shop, day, items, payments, booking=None, voided=False, tenant=None):
    """``items``: (kind, person, service, price, discount, VAT rate, commission)."""
    record = Sale.objects.create(
        tenant=tenant or shop.tenant,
        booking=booking,
        date=day,
        performed_on=day,
        total=sum((Decimal(item[3]) for item in items), Decimal(0)),
        is_voided=voided,
    )
    for position, (kind, person, service, price, discount, vat, commission) in enumerate(items):
        SaleItem.objects.create(
            tenant=record.tenant,
            sale=record,
            position=position,
            kind=kind,
            name=service.name if service else "Voucher",
            service=service,
            staff_member=person,
            list_price=Decimal(price) + Decimal(discount),
            discount=Decimal(discount),
            price=Decimal(price),
            vat_rate=vat,
            commission_amount=Decimal(commission),
            voucher=voucher_for(record, price) if kind == "voucher" else None,
        )
    for method, amount in payments:
        SalePayment.objects.create(
            tenant=record.tenant,
            sale=record,
            method=method,
            amount=Decimal(amount),
            voucher=voucher_for(record, amount) if method == "voucher" else None,
        )
    return record


def service(shop, person, day, price="120.00", discount="0.00", commission="36.00", item=None):
    booking = visit(shop, person=person, start=at(10, date=day), status=BookingStatus.COMPLETED)
    return sale(
        shop,
        day,
        [("service", person, item or shop.manicure, price, discount, "23", commission)],
        [("card", price)] if Decimal(price) > 0 else [],
        booking=booking,
    )


@pytest.fixture
def november(salon):
    day = dt.date(2026, 11, 3)
    service(salon, salon.ania, day)
    service(salon, salon.ania, dt.date(2026, 11, 20), price="150.00", commission="45.00")
    service(salon, salon.ola, day, price="90.00", discount="10.00", commission="27.00")
    two = visit(salon, start=at(12, date=day), status=BookingStatus.COMPLETED)
    sale(
        salon,
        day,
        [
            ("service", salon.ania, salon.manicure, "100.00", "0.00", "23", "30.00"),
            ("service", salon.ania, salon.pedicure, "50.00", "0.00", "8", "15.00"),
        ],
        [("card", "100.00"), ("cash", "50.00")],
        booking=two,
    )
    sale(
        salon,
        day,
        [("service", salon.ania, salon.manicure, "500", "0", "23", "150")],
        [],
        voided=True,
    )
    visit(salon, start=at(14, date=day), status=BookingStatus.NO_SHOW)
    return salon


def test_people_count_visits_services_revenue_commission_and_no_shows(owner, november):
    report = owner.get(PEOPLE, NOVEMBER).json()
    rows = {row["name"]: row for row in report["rows"]}

    assert report["period"] == {"kind": "month", "start": "2026-11-01", "last_day": "2026-11-30"}
    assert {
        key: rows["Ania Kowal"][key] for key in rows["Ania Kowal"] if key != "staff_member"
    } == {
        "name": "Ania Kowal",
        "color": rows["Ania Kowal"]["color"],
        "visits": 3,
        "services": 4,
        "revenue": "420.00",
        "average": "140.00",
        "commission": "126.00",
        "no_shows": 1,
    }
    assert (rows["Ola Nowak"]["visits"], rows["Ola Nowak"]["revenue"]) == (1, "90.00")
    assert (report["total"]["visits"], report["total"]["revenue"]) == (4, "510.00")


def test_commission_needs_the_earnings_permission(api_client_for, tenant_a, november):
    viewer = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.VIEW_FINANCE])

    report = viewer.get(PEOPLE, NOVEMBER).json()

    assert {row["commission"] for row in report["rows"]} == {None}
    assert report["total"]["commission"] is None


def test_the_year_is_the_sum_of_its_months(owner, salon):
    sold = [(1, "100.00"), (3, "120.00"), (3, "80.00"), (11, "150.00"), (12, "60.00")]
    for index, (month, price) in enumerate(sold):
        service(
            salon, salon.ania, dt.date(2026, month, 10 + index), price=price, commission="10.00"
        )
    service(salon, salon.ola, dt.date(2026, 6, 1), price="90.00")
    service(salon, salon.ola, dt.date(2027, 1, 2), price="999.00")
    visit(salon, start=at(9, date=dt.date(2026, 7, 7)), status=BookingStatus.NO_SHOW)

    year = owner.get(PEOPLE, {"period": "year", "date": "2026-05-05"}).json()
    months = [
        owner.get(PEOPLE, {"period": "month", "date": f"2026-{month:02}-01"}).json()
        for month in range(1, 13)
    ]

    fields = ("visits", "services", "revenue", "commission", "no_shows")
    for row in year["rows"]:
        summed = [
            month_row
            for month in months
            for month_row in month["rows"]
            if month_row["staff_member"] == row["staff_member"]
        ]
        for name in fields:
            assert Decimal(row[name]) == sum(Decimal(entry[name]) for entry in summed), name
    assert year["total"]["revenue"] == "600.00"


def test_services_by_category_with_averages_and_discounts(owner, november):
    beauty = ServiceCategory.objects.create(tenant=november.tenant, name="Kosmetologia")
    november.consultation.category = beauty
    november.consultation.save()
    service(november, november.ola, dt.date(2026, 11, 9), price="0.00", item=november.consultation)

    report = owner.get(SERVICES, NOVEMBER).json()

    assert [
        (row["name"], row["count"], row["revenue"], row["average"], row["discounts"])
        for row in report["rows"]
    ] == [
        ("Manicure hybrydowy", 4, "460.00", "115.00", "10.00"),
        ("Pedicure", 1, "50.00", "50.00", "0.00"),
        ("Konsultacja", 1, "0.00", "0.00", "0.00"),
    ]
    assert [(row["name"], row["count"], row["revenue"]) for row in report["categories"]] == [
        ("Manicure", 5, "510.00"),
        ("Kosmetologia", 1, "0.00"),
    ]
    assert (report["total"]["count"], report["total"]["revenue"]) == (6, "510.00")


def test_payments_by_method_and_vat_rate_with_vouchers(owner, november, tenant_b):
    day = dt.date(2026, 11, 5)
    sale(november, day, [("voucher", None, None, "200.00", "0", "", "0")], [("blik", "200.00")])
    sale(
        november,
        day,
        [("service", november.ola, november.manicure, "120.00", "0", "23", "36.00")],
        [("voucher", "120.00")],
    )
    stranger = StaffMember.objects.create(tenant=tenant_b, first_name="Obca")
    sale(
        november,
        day,
        [("service", stranger, None, "999.00", "0", "23", "0")],
        [("card", "999.00")],
        tenant=tenant_b,
    )

    report = owner.get(PAYMENTS, NOVEMBER).json()
    methods = {row["method"]: row for row in report["methods"]}

    assert report["rates"] == ["23", "8", "voucher"]
    # 100 zł by card and 50 zł in cash for 100 zł at 23% and 50 zł at 8%, shared by price.
    assert methods["card"]["by_rate"] == {"23": "426.67", "8": "33.33", "voucher": "0.00"}
    assert methods["cash"]["by_rate"] == {"23": "33.33", "8": "16.67", "voucher": "0.00"}
    assert methods["blik"]["by_rate"] == {"23": "0.00", "8": "0.00", "voucher": "200.00"}
    assert (report["revenue"]["total"], report["vouchers_used"]["total"]) == ("710.00", "120.00")
    assert (report["vouchers_sold_count"], report["vouchers_sold"]) == (1, "200.00")


def test_the_file_has_polish_headers_and_hides_commission_without_earnings(
    owner, api_client_for, tenant_a, november
):
    viewer = api_client_for(
        tenant_a, role=Role.RECEPTION, permissions=[Perm.VIEW_FINANCE, Perm.EXPORT_DATA]
    )

    full = owner.get(EXPORT, {**NOVEMBER, "report": "people"})
    limited = viewer.get(EXPORT, {**NOVEMBER, "report": "people"})
    payments = owner.get(EXPORT, {**NOVEMBER, "report": "payments"})

    def rows(response):
        sheet = load_workbook(io.BytesIO(response.content)).active
        assert sheet is not None
        return [[cell.value for cell in row] for row in sheet.iter_rows()]

    assert full["Content-Disposition"] == 'attachment; filename="raport-osoby-2026-11.xlsx"'
    assert rows(full)[0] == [
        "Osoba",
        "Wizyty",
        "Usługi",
        "Przychód z usług",
        "Średnio na wizytę",
        "Prowizja",
        "Nie przyszła",
    ]
    assert rows(full)[-1][:4] == ["Razem", 4, 5, 510]
    assert "Prowizja" not in rows(limited)[0]
    assert rows(payments)[0] == ["Forma płatności", "Razem", "VAT 23%", "VAT 8%"]
    assert rows(payments)[-1][0] == "Przychód (bez wykorzystanych voucherów i karnetów)"


def test_reports_need_view_finance_and_files_export_data(api_client_for, tenant_a):
    staff = api_client_for(tenant_a, role=Role.STAFF)
    viewer = api_client_for(tenant_a, role=Role.RECEPTION, permissions=[Perm.VIEW_FINANCE])

    for url in (PEOPLE, SERVICES, PAYMENTS):
        assert staff.get(url).status_code == 403
    assert viewer.get(EXPORT, {"report": "people"}).status_code == 403


def test_the_last_month_with_data(api_client_for, tenant_a, tenant_b, salon):
    viewer = api_client_for(tenant_a, permissions=[Perm.VIEW_FINANCE])

    def last(report, client=viewer):
        return client.get(reverse("report-last-month"), {"report": report})

    assert last("people").json() == {"month": None}
    treatment = ("service", salon.ania, salon.manicure, "120.00", "0.00", "23", "0.00")
    product = ("product", None, None, "45.00", "0.00", "23", "0.00")
    closed = sale(salon, dt.date(2026, 10, 30), [treatment], [("card", "120.00")])
    # A visit of October checked out in November, and a product sold in December.
    Sale.objects.filter(pk=closed.pk).update(date=dt.date(2026, 11, 2))
    sale(salon, dt.date(2026, 12, 5), [product], [("card", "45.00")])
    sale(salon, dt.date(2027, 1, 5), [treatment], [("card", "120.00")], voided=True)

    assert last("people").json() == last("services").json() == {"month": "2026-10-01"}
    assert last("payments").json() == {"month": "2026-12-01"}
    assert last("else").status_code == 400
    assert last("people", api_client_for(tenant_b)).json() == {"month": None}
    assert last("people", api_client_for(tenant_a, role=Role.STAFF)).status_code == 403


def test_visits_by_source(api_client_for, tenant_b, salon):
    owner = api_client_for(salon.tenant)

    def booked(day, source, status):
        booking = visit(salon, start=at(10, date=day))
        Booking.objects.filter(pk=booking.pk).update(source=source, status=status)

    days = iter(range(2, 28))
    for source, status in [
        ("online", "completed"),
        ("online", "cancelled_client"),
        ("online", "deleted"),
        ("staff", "completed"),
        ("staff", "scheduled"),
        ("staff", "no_show"),
        ("staff", "cancelled_salon"),
    ]:
        booked(dt.date(2026, 11, next(days)), source, status)
    booked(dt.date(2026, 12, 1), "online", "completed")

    report = owner.get(SOURCES, NOVEMBER).json()
    names = ("source", "visits", "completed", "cancelled", "no_shows")
    assert [tuple(row[name] for name in names) for row in report["rows"]] == [
        ("staff", 4, 1, 1, 1),
        ("online", 2, 1, 1, 0),
    ]
    assert report["total"] == {"visits": 6, "completed": 2, "cancelled": 2, "no_shows": 1}
    assert api_client_for(tenant_b).get(SOURCES, NOVEMBER).json()["total"]["visits"] == 0
    assert api_client_for(salon.tenant, role=Role.STAFF).get(SOURCES, NOVEMBER).status_code == 403

    file = owner.get(EXPORT, {**NOVEMBER, "report": "sources"})
    sheet = load_workbook(io.BytesIO(file.content)).active
    assert sheet is not None
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert ["Zapisana online", 2, 1, 1, 0] in rows
    assert ["Razem", 6, 2, 2, 1] in rows
