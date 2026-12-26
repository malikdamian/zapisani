"""Removing a client's personal data on her request, and the copy for her (RODO-1)."""

import datetime as dt
import io
import json
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps
from django.contrib.postgres.fields import ArrayField
from django.core.management import CommandError, call_command
from django.db import models
from django.urls import reverse
from openpyxl import load_workbook

from bookings.models import BookingStatus, WaitlistEntry, WaitlistStatus
from bookings.tests.conftest import at
from clients.bm_import import ClientImportKind, analyse, apply_import
from clients.merge import merge_clients
from clients.models import Client, ClientConsent, ClientRemoval, ClientSource, ClientTag
from clients.removal import remove_client_data
from core.models import Perm, Role
from finance.recurring import tenant_today
from messaging.models import Message, MessageKind, MessageStatus
from sales.models import Package, Sale, SaleItem, SalePayment, Voucher
from sales.tests.conftest import PAST_MONDAY, visit

pytestmark = pytest.mark.django_db

PHONE = "+48601234567"
EMAIL = "zofia@poczta.example"
TEXT_FIELDS = (models.CharField, models.TextField, models.JSONField, ArrayField)


def url(client, name="client-data-removal"):
    return reverse(name, kwargs={"pk": client.pk})


def remove(api, client, name="Śliwińska", day=None):
    day = day or tenant_today(client.tenant)
    return api.post(url(client), {"typed_name": name, "requested_on": day}, format="json")


@pytest.fixture
def zofia(salon, owner):
    """A client with her data in every place that keeps some."""
    tenant = salon.tenant
    client = Client.objects.create(
        tenant=tenant,
        first_name="Zofia",
        last_name="Śliwińska",
        phone=PHONE,
        email=EMAIL,
        extra_contact="mąż 601 234 567",
        gender="female",
        birth_day=5,
        birth_month=6,
        birth_year=1990,
        address="Polna 1",
        postal_code="00-001",
        city="Warszawa",
        alert="Uczulenie na lateks",
        notes="Śliwińska lubi kawę",
        referral_source=ClientSource.objects.create(tenant=tenant, name="Instagram"),
        referred_by=salon.iwona,
        service_discount_pct=Decimal(10),
        external_id="1234",
        legacy_last_visit_at=at(9, date=PAST_MONDAY),
        legacy_last_staff=salon.ania,
        legacy_last_staff_text="Ania",
        online_blocked_at=at(9, date=PAST_MONDAY),
        online_blocked_by=owner.user,
        online_block_reason="Śliwińska nie przychodzi",
    )
    client.tags.add(ClientTag.objects.create(tenant=tenant, name="VIP"))
    ClientConsent.objects.create(
        tenant=tenant, client=client, channel="sms", purpose="marketing", granted=True,
        source="reception",
    )  # fmt: skip
    # Two versions of the note, so the history keeps an older text too.
    booking = visit(salon, start=at(10, date=PAST_MONDAY), client=client, status="completed")
    booking.note = "Zadzwonić do Śliwińskiej: 601234567"
    booking.save()
    booking.note = "Śliwińska prosi o ciszę"
    booking.save()
    cancelled = visit(salon, start=at(12, date=PAST_MONDAY), client=client)
    cancelled.status = BookingStatus.CANCELLED_CLIENT
    cancelled.cancel_note = f"Napisała z {EMAIL}"
    cancelled.save()
    sale = Sale.objects.create(
        tenant=tenant, booking=booking, client=client, date=PAST_MONDAY, performed_on=PAST_MONDAY,
        total=Decimal(120), note="Rachunek dla Śliwińska", received_by=salon.ania,
    )  # fmt: skip
    SaleItem.objects.create(
        tenant=tenant, sale=sale, kind="service", booking_item=booking.items.get(),
        service=salon.manicure, name="Manicure hybrydowy", staff_member=salon.ania,
        list_price=Decimal(120), price=Decimal(120),
    )  # fmt: skip
    SalePayment.objects.create(tenant=tenant, sale=sale, method="card", amount=Decimal(120))
    Sale.objects.create(
        tenant=tenant, client=client, date=PAST_MONDAY, performed_on=PAST_MONDAY,
        total=Decimal(50), is_voided=True, void_reason="Śliwińska zapłaciła dwa razy",
    )  # fmt: skip
    WaitlistEntry.objects.create(
        tenant=tenant, client=client, service=salon.manicure, note="Śliwińska: po 15",
        date_from=PAST_MONDAY, date_to=PAST_MONDAY,
    )  # fmt: skip
    for number, status in enumerate((MessageStatus.DELIVERED, MessageStatus.SCHEDULED)):
        Message.objects.create(
            tenant=tenant, client=client, kind=MessageKind.MANUAL, channel="sms", status=status,
            recipient=PHONE, text="Zofia Śliwińska, zapraszamy!", error=f"550 {EMAIL}",
            due_at=at(9 + number),
        )  # fmt: skip
    vouchers: dict[str, dict[str, Any]] = {
        "HERS": {"recipient": client, "recipient_name": "Zofia Śliwińska"},
        "TYPED": {"recipient_name": "sliwinska  ZOFIA"},
        "GIFT": {"buyer": client, "recipient_name": "Maria Nowak"},
    }
    for code, fields in vouchers.items():
        Voucher.objects.create(
            tenant=tenant, code=code, value=Decimal(100), balance=Decimal(100),
            valid_until=dt.date(2099, 1, 1), **fields,
        )  # fmt: skip
    for name, until, fields in (
        ("Laser łydki", dt.date(2099, 1, 1), {"note": "Śliwińska płaci w ratach"}),
        ("Laser pachy", PAST_MONDAY, {"end_reason": "Śliwińska wyjechała"}),
    ):
        Package.objects.create(
            tenant=tenant, client=client, name=name, treatments=6, price=Decimal(600),
            vat_rate="8", valid_until=until, **fields,
        )  # fmt: skip
    salon.iwona.referred_by_text = "Zofia Śliwińska"
    salon.iwona.save()
    return client


def places_with(*needles: str) -> list[str]:
    """Every column of every table, history included, that holds one of the texts."""
    found = []
    for model in apps.get_models(include_auto_created=True):
        for field in model._meta.concrete_fields:
            if not isinstance(field, TEXT_FIELDS):
                continue
            for value in model._base_manager.values_list(field.attname, flat=True):
                text = str(value).lower()
                if any(needle.lower() in text for needle in needles):
                    found.append(f"{model.__name__}.{field.name}: {value}")
    return found


# --- What goes and what stays ---------------------------------------------


def test_no_table_keeps_her_phone_email_or_last_name(owner, zofia):
    needles = ("601234567", "601 234 567", EMAIL, "śliwińsk", "sliwinsk", "lateks", "1234")
    assert len(places_with(*needles)) > 20

    assert remove(owner, zofia).status_code == 200

    assert places_with(*needles) == []


def test_the_client_is_archived_without_her_data(owner, zofia):
    response = remove(owner, zofia, name="  sliwinska ")

    body = response.json()
    assert (body["first_name"], body["last_name"]) == ("Klientka usunięta", "")
    assert body["is_archived"] is True
    assert body["data_removed_at"] is not None
    assert body["tags"] == []
    assert body["external_id"] == body["alert"] == body["address"] == ""
    assert body["birth_day"] is body["referral_source"] is body["referred_by"] is None
    assert body["service_discount_pct"] == "0.00"
    assert body["legacy_last_visit_at"] is None


def test_texts_of_other_people_stay(owner, zofia, salon):
    other = Client.objects.create(
        tenant=salon.tenant, first_name="Zofia", referred_by_text="Zofia Lis", notes="Bez zmian"
    )
    booking = visit(salon, start=at(11, date=PAST_MONDAY), client=salon.iwona, status="completed")
    booking.note = "Woli rano"
    booking.save()

    remove(owner, zofia)

    other.refresh_from_db()
    booking.refresh_from_db()
    assert (other.first_name, other.referred_by_text, other.notes) == (
        "Zofia",
        "Zofia Lis",
        "Bez zmian",
    )
    assert booking.note == "Woli rano"
    assert Voucher.objects.get(code="GIFT").recipient_name == "Maria Nowak"


def test_a_reason_for_voiding_that_does_not_name_her_stays(owner, zofia):
    sale = Sale.objects.get(is_voided=True)
    sale.void_reason = "Zła kwota"
    sale.save()

    remove(owner, zofia)

    sale.refresh_from_db()
    assert sale.void_reason == "Zła kwota"


def test_visits_sales_and_reports_stay_the_same(owner, zofia):
    names = ("report-people", "report-services", "report-payments")
    period = {"period": "month", "date": PAST_MONDAY}

    def numbers():
        reports = [owner.get(reverse(name), period) for name in names]
        assert all(report.status_code == 200 for report in reports)
        sales = Sale.objects.order_by("pk").values_list("date", "total", "client", "is_voided")
        return [report.json() for report in reports], list(sales)

    before = numbers()
    assert "120.00" in json.dumps(before[0])

    remove(owner, zofia)

    assert numbers() == before
    assert zofia.bookings.count() == 2


def test_waiting_entries_and_messages_do_not_go_on(owner, zofia):
    remove(owner, zofia)

    assert WaitlistEntry.objects.get().status == WaitlistStatus.CLOSED
    assert set(Message.objects.values_list("status", flat=True)) == {
        MessageStatus.DELIVERED,
        MessageStatus.CANCELLED,
    }


def test_an_open_form_cannot_write_the_old_note_back(owner, zofia):
    version = zofia.bookings.get(status="completed").version

    remove(owner, zofia)

    assert zofia.bookings.get(status="completed").version > version


def test_the_history_still_shows_who_changed_the_client_and_when(owner, zofia):
    zofia.city = "Kraków"
    zofia.save()
    dates = set(zofia.history.values_list("history_date", flat=True))

    remove(owner, zofia)

    assert dates < set(zofia.history.values_list("history_date", flat=True))
    history = owner.get(reverse("client-history", kwargs={"pk": zofia.pk}))
    assert "Kraków" not in history.content.decode()


def test_an_earlier_last_name_is_found_too(owner, zofia, salon):
    Voucher.objects.create(
        tenant=salon.tenant, code="OLD", value=Decimal(10), balance=Decimal(10),
        valid_until=dt.date(2099, 1, 1), recipient_name="Zofia Panieńska",
    )  # fmt: skip
    zofia.last_name = "Panieńska"
    zofia.save()
    zofia.last_name = "Śliwińska"
    zofia.save()

    remove(owner, zofia)

    assert places_with("panieńsk", "paniensk") == []


def test_clients_merged_into_her_are_cleared_too(owner, zofia, salon):
    def duplicate(first_name, code):
        return Client.objects.create(
            tenant=salon.tenant, first_name=first_name, last_name="Duplikatowa",
            phone="+48999888777", external_id=code,
        )  # fmt: skip

    first, second = duplicate("Zosia", "77001"), duplicate("Zofka", "77002")
    merge_clients(first, second, [])
    merge_clients(zofia, first, [])

    remove(owner, zofia)

    assert places_with("duplikatow", "999888777", "77001", "77002") == []
    assert ClientRemoval.objects.count() == 3
    assert Client.objects.exclude(data_removed_at=None).count() == 3


def test_another_business_is_never_touched(owner, zofia, tenant_b):
    twin = Client.objects.create(
        tenant=tenant_b, first_name="Zofia", last_name="Śliwińska", phone=PHONE, email=EMAIL
    )
    friend = Client.objects.create(
        tenant=tenant_b, first_name="Ewa", referred_by_text="Zofia Śliwińska"
    )
    Voucher.objects.create(
        tenant=tenant_b, code="B", value=Decimal(10), balance=Decimal(10),
        valid_until=dt.date(2099, 1, 1), recipient_name="Zofia Śliwińska",
    )  # fmt: skip

    remove(owner, zofia)

    twin.refresh_from_db()
    friend.refresh_from_db()
    assert (twin.last_name, twin.phone, twin.data_removed_at) == ("Śliwińska", PHONE, None)
    assert twin.history.get().phone == PHONE
    assert friend.referred_by_text == "Zofia Śliwińska"
    assert Voucher.objects.get(code="B").recipient_name == "Zofia Śliwińska"


# --- Before the removal ---------------------------------------------


@pytest.mark.parametrize(
    ("start", "state"),
    [
        (at(10), {"planned_visits": 1, "visits_to_check_out": 0}),
        (at(14, date=PAST_MONDAY), {"planned_visits": 0, "visits_to_check_out": 1}),
    ],
)
def test_an_open_visit_stops_the_removal(owner, zofia, salon, start, state):
    visit(salon, start=start, client=zofia)

    assert owner.get(url(zofia)).json() == {
        **state,
        "unused_vouchers": ["HERS"],
        "active_packages": ["Laser łydki"],
        "sealed_forms": 0,
        "sealed_until": None,
        "birth_date_needed": False,
    }
    assert remove(owner, zofia).status_code == 400

    zofia.refresh_from_db()
    assert zofia.phone == PHONE
    assert not ClientRemoval.objects.exists()


def test_the_name_must_be_typed_and_the_request_not_in_the_future(owner, zofia):
    tomorrow = tenant_today(zofia.tenant) + dt.timedelta(days=1)

    assert "typed_name" in remove(owner, zofia, name="Kowalska").json()
    assert "requested_on" in remove(owner, zofia, day=tomorrow).json()

    zofia.refresh_from_db()
    assert zofia.data_removed_at is None


def test_a_client_without_a_last_name_is_confirmed_with_the_first_one(owner, tenant_a):
    client = Client.objects.create(tenant=tenant_a, first_name="Kasia", phone=PHONE)

    assert remove(owner, client, name="kasia").status_code == 200


def test_a_merged_record_is_removed_only_with_the_one_that_stayed(owner, zofia, salon):
    merge_clients(salon.iwona, zofia, [])
    zofia.refresh_from_db()

    assert remove(owner, zofia).status_code == 400


def test_a_removed_client_cannot_come_back(owner, zofia, salon):
    remove(owner, zofia)
    card = reverse("client-detail", kwargs={"pk": zofia.pk})
    bulk = reverse("client-bulk")
    merge = reverse("client-merge", kwargs={"pk": salon.iwona.pk})

    assert owner.patch(card, {"first_name": "Zofia"}, format="json").status_code == 400
    restore = {"ids": [zofia.pk], "action": "restore"}
    assert owner.post(bulk, restore, format="json").status_code == 400
    assert owner.post(merge, {"other": zofia.pk, "take": []}, format="json").status_code == 400
    assert remove(owner, zofia, name="Klientka usunięta").status_code == 400
    assert ClientRemoval.objects.count() == 1


# --- Permissions ---------------------------------------------


@pytest.mark.parametrize("role", [Role.MANAGER, Role.RECEPTION, Role.STAFF])
def test_only_the_owner_removes_data_by_default(api_client_for, zofia, role):
    api = api_client_for(zofia.tenant, role=role)

    assert api.get(url(zofia)).status_code == 403
    assert remove(api, zofia).status_code == 403


def test_the_flag_can_be_given_to_someone_else(api_client_for, zofia):
    api = api_client_for(zofia.tenant, role=Role.RECEPTION, permissions=[Perm.REMOVE_CLIENT_DATA])

    assert remove(api, zofia).status_code == 200


def test_the_copy_needs_export_data(api_client_for, zofia):
    without = api_client_for(zofia.tenant, role=Role.RECEPTION)
    allowed = api_client_for(zofia.tenant, role=Role.STAFF, permissions=[Perm.EXPORT_DATA])

    assert without.get(url(zofia, "client-data-copy")).status_code == 403
    assert allowed.get(url(zofia, "client-data-copy")).status_code == 200


def test_another_business_gets_neither(api_client_for, zofia, tenant_b):
    api = api_client_for(tenant_b)

    assert api.get(url(zofia)).status_code == 404
    assert remove(api, zofia).status_code == 404
    assert api.get(url(zofia, "client-data-copy")).status_code == 404


# --- The log, the import and a restored backup ---------------------------------------------


def test_the_log_says_who_and_when_without_personal_data(owner, zofia):
    day = tenant_today(zofia.tenant) - dt.timedelta(days=3)

    remove(owner, zofia, day=day)

    removal = ClientRemoval.objects.get()
    assert (removal.client, removal.requested_on, removal.removed_by) == (zofia, day, owner.user)
    assert len(removal.external_id_hash) == 64


def rows(code="1234"):
    fields = {"external_id": code, "name": "Zofia Śliwińska", "phone": "601234567"}
    return [(2, fields)]


def test_a_second_import_skips_her(owner, zofia, tenant_b, settings):
    remove(owner, zofia)
    # Still recognised after the secret key is changed.
    settings.SECRET_KEY_FALLBACKS = [settings.SECRET_KEY]
    settings.SECRET_KEY = "another-key-for-tests"

    preview = analyse(zofia.tenant, rows())
    apply_import(zofia.tenant, preview, None)

    assert preview.rows[0].kind == ClientImportKind.SKIPPED
    assert preview.rows[0].codes == {"data_removed"}
    assert places_with("601234567") == []
    assert analyse(zofia.tenant, rows("999")).rows[0].kind != ClientImportKind.SKIPPED
    assert analyse(tenant_b, rows()).rows[0].kind != ClientImportKind.SKIPPED


def exported() -> str:
    out = io.StringIO()
    call_command("client_removals", "export", stdout=out)
    return out.getvalue()


def test_removals_are_repeated_on_a_restored_backup(owner, zofia, salon, tmp_path):
    zofia_before = {field.attname: getattr(zofia, field.attname) for field in
                    Client._meta.concrete_fields}  # fmt: skip
    remove(owner, zofia)
    file = tmp_path / "removals.jsonl"
    file.write_text(exported(), encoding="utf-8")
    assert "liwi" not in file.read_text(encoding="utf-8")
    moment = ClientRemoval.objects.get().removed_at
    # The backup is from before the removal, when she still had a planned visit.
    ClientRemoval.objects.all().delete()
    Client.objects.filter(pk=zofia.pk).update(**zofia_before)
    visit(salon, client=zofia)

    call_command("client_removals", "repeat", str(file), stdout=io.StringIO())
    call_command("client_removals", "repeat", str(file), stdout=io.StringIO())

    assert places_with("601234567", "śliwińsk") == []
    assert ClientRemoval.objects.get().removed_at == moment


def test_repeating_says_what_is_wrong_with_the_file(db, tmp_path):
    file = tmp_path / "broken.jsonl"
    file.write_text('{"tenant": 1}\n', encoding="utf-8")

    with pytest.raises(CommandError, match="Cannot read"):
        call_command("client_removals", "repeat", str(file))


def test_a_repeated_removal_needs_no_user(zofia):
    remove_client_data(zofia, requested_on=PAST_MONDAY, user=None, repeated=True)

    assert ClientRemoval.objects.get().removed_by is None


# --- The copy of the data ---------------------------------------------


def test_the_copy_has_everything_about_her(owner, zofia, salon):
    visit(salon, start=at(9, date=PAST_MONDAY), client=salon.iwona, status="completed")

    response = owner.get(url(zofia, "client-data-copy"))

    book = load_workbook(io.BytesIO(response.content))
    sheets = {
        sheet.title: "\n".join(
            " | ".join(str(value) for value in row) for row in sheet.iter_rows(values_only=True)
        )
        for sheet in book
    }
    assert list(sheets) == [
        "Dane",
        "Zgody",
        "Wizyty",
        "Zakupy",
        "Vouchery",
        "Karnety",
        "Wiadomości",
        "Karty",
        "Zapisy zabiegów",
    ]
    assert all(
        text in sheets["Dane"]
        for text in (PHONE, EMAIL, "lateks", "VIP", "05.06.1990", "nie przychodzi")
    )
    assert "Marketing | tak" in sheets["Zgody"]
    assert "Śliwińska prosi o ciszę" in sheets["Wizyty"]
    assert book["Wizyty"].max_row == 3
    assert "Manicure hybrydowy" in sheets["Zakupy"]
    assert "HERS" in sheets["Vouchery"]
    assert "Laser łydki | 6 | 6 | 600" in sheets["Karnety"]
    assert "płaci w ratach" in sheets["Karnety"]
    assert "zapraszamy" in sheets["Wiadomości"]
    assert "Śliwińska" not in response["Content-Disposition"]
