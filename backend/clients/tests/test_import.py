"""The Beautymanago client import. Files are generated here with fictional people; real exports
never go to the repository."""

import csv
import datetime as dt
import io
from decimal import Decimal
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from clients.bm_import import column_field
from clients.models import Client, ClientConsent, ClientSource, ClientTag
from core.models import Perm, Role
from staff.models import StaffMember

pytestmark = pytest.mark.django_db

# The 27 columns of the Beautymanago client export, in its order.
HEADERS = [
    "Kod klienta",
    "Data dodania",
    "Imię i nazwisko",
    "Płeć",
    "Telefon komórkowy",
    "Email",
    "Dodatkowy kontakt",
    "Skąd klient wie o salonie",
    "Dzień i miesiąc urodzin",
    "Rok urodzin",
    "Dzień i miesiąc imienin",
    "Zgoda na powiadomienia SMS",
    "Zgoda na reklamę SMS",
    "Zgoda na powiadomienia email",
    "Zgoda na reklamę email",
    "Rabat na usługi (%)",
    "Rabat na produkty (%)",
    "Należy do grup",
    "Ważna informacja",
    "Notatka",
    "Adres",
    "Kod pocztowy",
    "Miejscowość",
    "Data ostatniej wizyty",
    "Pracownik ostatniej wizyty",
    "Osoba polecająca",
    "Data kolejnej wizyty",
]


def row(**values: str) -> list[str]:
    """A row of the export; ``values`` are keyed by the column's index name below."""
    keys = [
        "code", "added", "name", "gender", "phone", "email", "extra", "source", "birthday",
        "year", "name_day", "sms_notifications", "sms_marketing", "email_notifications",
        "email_marketing", "service_discount", "product_discount", "groups", "alert", "notes",
        "address", "postal_code", "city", "last_visit", "last_staff", "referrer", "next_visit",
    ]  # fmt: skip
    return [values.get(key, "") for key in keys]


SAMPLE = [
    row(
        code="10482", added="2021-03-12", name="Zofia Lis ", gender="K", phone="601 234 567",
        email="Zofia.Lis@Example.com", source="Polecenie", birthday="14.03",
        sms_notifications="TAK", sms_marketing="NIE", email_notifications="TAK",
        email_marketing="TAK", service_discount="10", groups="stałe klientki",
        alert="Uczulenie na lateks", notes="Hybryda tylko nude.\nPłaci kartą.",
        address="ul. Ogrodowa 5", postal_code="00-001", city="Miasto",
        last_visit="2026-11-28", last_staff="Basia Nowak", referrer="Iwona Pawlak",
        next_visit="2026-12-22 06:30",
    ),
    row(code="10483", name="Iwona Pawlak", phone="504300781", groups="stałe klientki, VIP"),
    row(code="10484", name="Ewa Duda", phone="123123123", email="ewa@example.com"),
    row(code="10485", name="Paulina Kos", phone="601-234-567"),
    row(code="10486", name="Anna Maria Nowak Kot", phone="692 101 202"),
    row(code="10487", name="Jola"),
    row(code="10488", name="Natalia Sowa", phone="tel. 601", last_staff="Kasia Nikt"),
    row(code="10489", name=""),
]  # fmt: skip


def tsv(rows: list[list[str]], headers: list[str] = HEADERS) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\r\n")
    writer.writerow(headers)
    # Beautymanago cuts off empty fields at the end of a row.
    for values in rows:
        while values and not values[-1]:
            values = values[:-1]
        writer.writerow(values)
    return buffer.getvalue().encode("utf-8")


def upload(content: bytes, name: str = "klienci.tsv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content)


def preview(client, content: bytes):
    return client.post(reverse("client-import-preview"), {"file": upload(content)})


def run_import(client, content: bytes):
    return client.post(reverse("client-import"), {"file": upload(content)})


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def basia(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Basia", last_name="Nowak")


def by_number(response) -> dict[int, dict[str, Any]]:
    return {item["number"]: item for item in response.json()["rows"]}


def codes(item) -> list[str]:
    return [issue["code"] for issue in item["issues"]]


# --- Columns -----------------------------------------------------------------------------------


def test_every_column_of_the_export_is_recognised():
    fields = [column_field(header) for header in HEADERS]

    assert fields == [
        "external_id", "created_at", "name", "gender", "phone", "email", "extra_contact",
        "referral_source", "birthday", "birth_year", None, "consent_sms_notifications",
        "consent_sms_marketing", "consent_email_notifications", "consent_email_marketing",
        "service_discount", "product_discount", "groups", "alert", "notes", "address",
        "postal_code", "city", "last_visit", "last_staff", "referred_by", "next_visit",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("header", "field"),
    [
        ("Polecona przez", "referred_by"),
        ("Ostatni pracownik", "last_staff"),
        ("Następna wizyta", "next_visit"),
        ("Ostatnia wizyta", "last_visit"),
        ("Zgoda na przypomnienia SMS", "consent_sms_notifications"),
        ("Zgoda marketingowa e-mail", "consent_email_marketing"),
        ("Nieznana kolumna", None),
    ],
)
def test_other_spellings_of_the_headers(header, field):
    assert column_field(header) == field


# --- Preview -----------------------------------------------------------------------------------


def test_the_preview_shows_what_happens_to_each_row_and_saves_nothing(owner, basia):
    response = preview(owner, tsv(SAMPLE))

    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["counts"] == {"new": 3, "update": 0, "same_phone": 1, "check": 3, "skipped": 1}
    assert body["same_phone_rows"] == 1
    assert body["next_visits"] == 1
    rows = by_number(response)
    zofia = rows[2]
    assert (zofia["first_name"], zofia["last_name"], zofia["phone"]) == (
        "Zofia",
        "Lis",
        "+48601234567",
    )
    assert zofia["email"] == "zofia.lis@example.com"
    assert zofia["tags"] == ["stałe klientki"]
    assert zofia["consents"] == {
        "consent_sms_notifications": True,
        "consent_sms_marketing": False,
        "consent_email_notifications": True,
        "consent_email_marketing": True,
    }
    assert codes(zofia) == ["next_visit", "referrer_found"]
    assert rows[3]["tags"] == ["stałe klientki", "VIP"]
    assert codes(rows[4]) == ["placeholder_phone"]
    assert rows[4]["kind"] == "new"
    assert rows[5]["kind"] == "same_phone"
    assert rows[5]["issues"] == [{"code": "same_phone", "row": 2, "name": ""}]
    assert (rows[6]["first_name"], rows[6]["last_name"]) == ("Anna", "Maria Nowak Kot")
    assert codes(rows[6]) == ["name_many_words"]
    assert codes(rows[7]) == ["name_one_word", "no_contact"]
    assert codes(rows[8]) == ["invalid_phone", "no_contact", "staff_as_text"]
    assert rows[9]["kind"] == "skipped"
    assert not Client.objects.exists()


def test_a_phone_of_a_client_already_in_the_salon_is_a_merge_suggestion(owner, tenant_a):
    Client.objects.create(
        tenant=tenant_a, first_name="Ola", last_name="Zając", phone="+48504300781"
    )

    rows = by_number(preview(owner, tsv(SAMPLE)))

    assert rows[3]["issues"][0] == {"code": "same_phone", "row": None, "name": "Ola Zając"}


def test_a_code_twice_in_the_file_imports_the_first_row(owner):
    rows = by_number(
        preview(owner, tsv([row(code="1", name="Ala Kot"), row(code="1", name="Ela Kot")]))
    )

    assert rows[3]["kind"] == "skipped"
    assert codes(rows[3]) == ["duplicate_code"]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\t\t\r\n", "Plik jest pusty."),
        (b"Nazwa\tCena\r\nManicure\t100\r\n", "Imię i nazwisko"),
    ],
)
def test_a_file_that_is_no_client_export(owner, content, message):
    response = preview(owner, content)

    assert response.status_code == 400
    assert message in response.json()["file"][0]


def test_an_xlsx_export_reads_the_same(owner):
    workbook = Workbook()
    sheet = workbook.active
    assert isinstance(sheet, Worksheet)
    sheet.append(HEADERS)
    sheet.append(row(code="7", added="", name="Ala Kot", phone="601234567"))
    sheet["B2"] = dt.datetime(2021, 3, 12, 10, 0)
    buffer = io.BytesIO()
    workbook.save(buffer)

    response = preview(owner, buffer.getvalue())

    assert response.status_code == 200, response.json()
    assert by_number(response)[2]["phone"] == "+48601234567"


# --- Import ------------------------------------------------------------------------------------


def test_the_import_creates_the_clients_with_their_data(owner, tenant_a, basia):
    response = run_import(owner, tsv(SAMPLE))

    assert response.status_code == 200, response.json()
    assert response.json() == {
        "created": 7,
        "updated": 0,
        "unchanged": 0,
        "skipped": 1,
        "tags_created": 2,
        "sources_created": 1,
    }
    zofia = Client.objects.get(external_id="10482")
    assert (zofia.first_name, zofia.last_name, zofia.gender) == ("Zofia", "Lis", "female")
    assert (zofia.birth_day, zofia.birth_month, zofia.birth_year) == (14, 3, None)
    assert zofia.service_discount_pct == Decimal("10.00")
    assert zofia.notes == "Hybryda tylko nude.\nPłaci kartą."
    assert zofia.referral_source == ClientSource.objects.get(name="Polecenie")
    assert zofia.referred_by == Client.objects.get(external_id="10483")
    assert zofia.legacy_last_staff == basia
    assert zofia.legacy_last_visit_at is not None
    assert timezone.localtime(zofia.legacy_last_visit_at).date() == dt.date(2026, 11, 28)
    assert timezone.localtime(zofia.created_at).date() == dt.date(2021, 3, 12)
    assert [tag.name for tag in zofia.tags.all()] == ["stałe klientki"]
    consents = ClientConsent.objects.filter(client=zofia)
    assert consents.count() == 4
    assert {consent.source for consent in consents} == {"import"}
    assert {consent.recorded_by for consent in consents} == {owner.user}
    assert Client.objects.get(external_id="10484").phone == ""
    natalia = Client.objects.get(external_id="10488")
    assert (natalia.phone, natalia.legacy_last_staff_text) == ("", "Kasia Nikt")
    # The same phone is never merged on its own.
    assert Client.objects.filter(phone="+48601234567").count() == 2


def test_importing_the_same_file_twice_changes_nothing_the_second_time(owner, tenant_a, basia):
    run_import(owner, tsv(SAMPLE))
    consents = ClientConsent.objects.count()
    history = Client.history.count()

    second = preview(owner, tsv(SAMPLE)).json()
    response = run_import(owner, tsv(SAMPLE))

    assert second["counts"] == {"new": 0, "update": 7, "same_phone": 0, "check": 0, "skipped": 1}
    assert all(not item["changed_fields"] for item in second["rows"] if item["kind"] == "update")
    assert response.json() == {
        "created": 0,
        "updated": 0,
        "unchanged": 7,
        "skipped": 1,
        "tags_created": 0,
        "sources_created": 0,
    }
    assert ClientConsent.objects.count() == consents
    assert Client.history.count() == history
    assert Client.objects.count() == 7


def test_a_newer_export_updates_the_clients_by_their_code(owner, tenant_a):
    run_import(owner, tsv([row(code="1", name="Ala Kot", phone="601234567", alert="Cukrzyca")]))
    newer = tsv([row(code="1", name="Ala Kot", phone="601234567", email="ala@example.com")])

    rows = by_number(preview(owner, newer))
    response = run_import(owner, newer)

    assert rows[2]["changed_fields"] == ["email"]
    assert response.json()["updated"] == 1
    ala = Client.objects.get(external_id="1")
    assert ala.email == "ala@example.com"
    # An empty field in the file never clears a value.
    assert ala.alert == "Cukrzyca"


def test_a_consent_recorded_in_the_salon_wins_over_the_export(owner, tenant_a):
    run_import(owner, tsv([row(code="1", name="Ala Kot", phone="601234567", sms_marketing="TAK")]))
    ala = Client.objects.get(external_id="1")
    ClientConsent.objects.create(
        tenant=tenant_a, client=ala, channel="sms", purpose="marketing", granted=False,
        source="reception",
    )  # fmt: skip

    run_import(owner, tsv([row(code="1", name="Ala Kot", phone="601234567", sms_marketing="TAK")]))

    sms_marketing = ala.consents.filter(channel="sms", purpose="marketing")
    assert sms_marketing[0].granted is False
    assert sms_marketing.count() == 2


def test_codes_of_another_business_are_not_matched(owner, tenant_b):
    Client.objects.create(tenant=tenant_b, first_name="Obca", external_id="10482")

    response = run_import(owner, tsv(SAMPLE[:1]))

    assert response.json()["created"] == 1
    assert Client.objects.filter(external_id="10482").count() == 2


def test_existing_tags_are_reused_whatever_the_case(owner, tenant_a):
    ClientTag.objects.create(tenant=tenant_a, name="Stałe klientki")

    response = run_import(owner, tsv(SAMPLE[:1]))

    assert response.json()["tags_created"] == 0


# --- Next visits -------------------------------------------------------------------------------


def test_the_next_visits_are_a_csv_for_the_switch_over(owner):
    content = tsv(
        [
            row(code="1", name="Ala Kot", phone="601234567", next_visit="2026-12-23 10:00"),
            row(code="2", name="Zofia Lis", next_visit="2026-12-22 06:30"),
            row(code="3", name="Ewa Duda"),
        ]
    )

    response = owner.post(reverse("client-import-next-visits"), {"file": upload(content)})

    assert response.status_code == 200
    assert 'filename="nastepne-wizyty.csv"' in response["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
    assert rows == [
        ["Następna wizyta", "Klientka", "Telefon", "Kod w Beautymanago"],
        ["22.12.2026 06:30", "Zofia Lis", "", "2"],
        ["23.12.2026 10:00", "Ala Kot", "+48601234567", "1"],
    ]


# --- Permissions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["client-import-preview", "client-import", "client-import-next-visits"]
)
def test_the_import_needs_manage_settings(api_client_for, tenant_a, name):
    reception = api_client_for(tenant_a, role=Role.RECEPTION)
    settings_only = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SETTINGS])

    assert reception.post(reverse(name), {"file": upload(tsv(SAMPLE))}).status_code == 403
    assert settings_only.post(reverse(name), {"file": upload(tsv(SAMPLE))}).status_code == 200
