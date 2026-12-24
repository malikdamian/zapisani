import csv
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from core.models import Perm, Role
from services.models import ResourceType, Service, ServiceCategory

pytestmark = pytest.mark.django_db

PREVIEW = reverse("service-import-preview")
IMPORT = reverse("service-import")

HEADER = [
    "Kod",
    "Kategoria",
    "Nazwa",
    "Czas (min)",
    "Cena",
    "Cena max",
    "Tylko jedna usługa w tym samym czasie",
    "Rezerwacja online",
    "Stanowisko",
    "Notatka",
    "VAT (%)",
]
# Made-up rows in the shape of the Beautymanago export.
ROWS = [
    [
        "BM1",
        "  MANICURE  ",
        "Manicure hybrydowy",
        "60",
        "120",
        "",
        "TAK",
        "TAK",
        "",
        "Trwały kolor.",
        "",
    ],
    ["BM2", "manicure", "Manicure  klasyczny", "45", "99,50", "", "NIE", "NIE", "", "", "8"],
    [
        "BM3",
        "Twarz",
        "Mezoterapia",
        "0",
        "800",
        "",
        "NIE",
        "TAK",
        "Gabinet kosmetologiczny",
        "Zabieg na twarz.\nCena 600 zł obowiązuje do końca października.",
        "",
    ],
    [
        "BM4",
        "Twarz",
        "Konsultacja",
        "",
        "150",
        "250",
        "NIE",
        "NIE",
        "gabinet kosmetologiczny",
        "",
        "",
    ],
    ["BM5", "Twarz", "mezoterapia", "60", "700", "", "NIE", "NIE", "", "", ""],
    ["BM6", "", "Recepcja", "60", "25", "", "NIE", "NIE", "", "", ""],
    ["BM7", "Brwi", "Henna", "17", "0", "", "NIE", "TAK", "Brwi i makijaż", "", ""],
    # Empty fields at the end are cut off in some rows.
    ["BM8", "Brwi", "Regulacja brwi", "20", "40"],
]
FIELDS = [
    "external_id",
    "category",
    "name",
    "duration_minutes",
    "price",
    "price_max",
    "vat_rate",
    "resource_type",
    "description",
    "is_online_bookable",
]


def tsv(rows=ROWS) -> SimpleUploadedFile:
    text = io.StringIO()
    writer = csv.writer(text, delimiter="\t", lineterminator="\n")
    writer.writerows([HEADER, *rows])
    return SimpleUploadedFile("cennik.tsv", text.getvalue().encode())


def xlsx(rows=ROWS) -> SimpleUploadedFile:
    workbook = Workbook()
    sheet = workbook.worksheets[0]
    sheet.append(HEADER)
    for row in rows:
        sheet.append([float(v) if v.isdigit() else v for v in row])
    data = io.BytesIO()
    workbook.save(data)
    return SimpleUploadedFile("cennik.xlsx", data.getvalue())


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def cabinet(tenant_a):
    return ResourceType.objects.create(tenant=tenant_a, name="Gabinet kosmetologiczny")


def preview(client, file=None):
    response = client.post(PREVIEW, {"file": file or tsv()}, format="multipart")
    assert response.status_code == 200, response.json()
    return response.json()["rows"]


def chosen(rows, *statuses):
    wanted = statuses or ("new", "update")
    return [{name: row[name] for name in FIELDS} for row in rows if row["status"] in wanted]


def run_import(client, rows):
    response = client.post(IMPORT, {"rows": rows}, format="json")
    assert response.status_code == 200, response.json()
    return response.json()


# --- Preview -------------------------------------------------------------------------------------


def test_the_preview_marks_every_row(owner, cabinet):
    rows = {row["external_id"]: row for row in preview(owner)}

    def summary(code):
        row = rows[code]
        return row["number"], row["status"], row["issues"], row["category"], row["name"]

    assert [summary(code) for code in rows] == [
        (2, "new", ["no_station"], "MANICURE", "Manicure hybrydowy"),
        (3, "new", ["no_station"], "MANICURE", "Manicure klasyczny"),
        (4, "new", [], "Twarz", "Mezoterapia"),
        (5, "new", [], "Twarz", "Konsultacja"),
        (6, "duplicate", ["no_station"], "Twarz", "mezoterapia"),
        (7, "skipped", ["not_a_service"], "Bez kategorii", "Recepcja"),
        (8, "new", ["duration_rounded", "zero_price", "unknown_station"], "Brwi", "Henna"),
        (9, "new", ["no_station"], "Brwi", "Regulacja brwi"),
    ]
    assert rows["BM5"]["duplicate_of"] == 4
    assert rows["BM1"] | {"number": None} == {
        "number": None,
        "status": "new",
        "issues": ["no_station"],
        "external_id": "BM1",
        "category": "MANICURE",
        "name": "Manicure hybrydowy",
        "duration_minutes": 60,
        "price": "120.00",
        "price_max": None,
        "vat_rate": "23",
        "station": "",
        "resource_type": None,
        "description": "Trwały kolor.",
        "dropped_note": "",
        "is_online_bookable": True,
        "service": None,
        "duplicate_of": None,
        "changes": [],
    }
    assert (rows["BM2"]["price"], rows["BM2"]["vat_rate"]) == ("99.50", "8")
    assert rows["BM3"]["duration_minutes"] is None
    assert rows["BM3"]["resource_type"] == cabinet.pk
    assert rows["BM3"]["description"] == "Zabieg na twarz."
    assert rows["BM3"]["dropped_note"] == "Cena 600 zł obowiązuje do końca października."
    assert (rows["BM4"]["price"], rows["BM4"]["price_max"]) == ("150.00", "250.00")
    assert rows["BM4"]["resource_type"] == cabinet.pk
    assert rows["BM7"]["duration_minutes"] == 20


def test_without_station_types_no_station_is_expected(owner):
    rows = preview(owner)

    assert rows[0]["issues"] == []


def test_the_preview_reads_xlsx_like_tsv(owner, cabinet):
    assert preview(owner, xlsx()) == preview(owner, tsv())


def test_the_preview_saves_nothing(owner, cabinet):
    preview(owner)

    assert not Service.objects.exists()
    assert not ServiceCategory.objects.exists()


@pytest.mark.parametrize(
    "file, error",
    [
        (
            SimpleUploadedFile("cennik.xlsx", b"%PDF-1.7\x00\x01"),
            "Prześlij plik XLSX, CSV lub TSV.",
        ),
        (
            SimpleUploadedFile("cennik.xlsx", b"PK\x03\x04broken"),
            "Nie da się odczytać tego pliku XLSX.",
        ),
        (
            SimpleUploadedFile("cennik.csv", b"Kod;Cena\nBM1;100\n"),
            "W pliku nie ma kolumny „Nazwa”.",
        ),
        (SimpleUploadedFile("cennik.csv", b"\n\n"), "Plik jest pusty."),
    ],
)
def test_files_that_are_not_price_lists_are_refused(owner, file, error):
    response = owner.post(PREVIEW, {"file": file}, format="multipart")

    assert (response.status_code, response.json()) == (400, {"file": [error]})


# --- Import --------------------------------------------------------------------------------------


def test_the_import_adds_categories_and_services_in_file_order(owner, cabinet, tenant_a):
    report = run_import(owner, chosen(preview(owner)))

    assert report == {"created": 6, "updated": 0, "unchanged": 0, "categories_created": 3}
    categories = ServiceCategory.objects.for_tenant(tenant_a).order_by("position")
    assert [
        (category.name, list(category.services.order_by("position").values_list("name", flat=True)))
        for category in categories
    ] == [
        ("MANICURE", ["Manicure hybrydowy", "Manicure klasyczny"]),
        ("Twarz", ["Mezoterapia", "Konsultacja"]),
        ("Brwi", ["Henna", "Regulacja brwi"]),
    ]
    consultation = Service.objects.get(external_id="BM4")
    assert (consultation.price, consultation.price_max) == (Decimal("150.00"), Decimal("250.00"))
    assert consultation.resource_type == cabinet
    assert consultation.tenant == tenant_a


def test_a_second_import_changes_nothing(owner, cabinet):
    run_import(owner, chosen(preview(owner)))
    history = Service.history.count()

    rows = preview(owner)
    report = run_import(owner, chosen(rows, "unchanged"))

    assert {row["status"] for row in rows if row["external_id"] != "BM5"} - {"skipped"} == {
        "unchanged"
    }
    assert all(row["changes"] == [] for row in rows)
    assert report == {"created": 0, "updated": 0, "unchanged": 6, "categories_created": 0}
    assert Service.history.count() == history


def test_a_return_interval_stays_on_the_next_import(owner, cabinet):
    run_import(owner, chosen(preview(owner)))
    manicure = Service.objects.get(external_id="BM1")
    manicure.return_weeks = 3
    manicure.price += 1
    manicure.save()

    rows = preview(owner)
    row = next(row for row in rows if row["external_id"] == "BM1")
    report = run_import(owner, [row])

    assert report["updated"] == 1
    manicure.refresh_from_db()
    assert manicure.return_weeks == 3


def test_a_station_chosen_in_zapisani_stays_on_the_next_import(owner, cabinet):
    run_import(owner, chosen(preview(owner)))
    manicure = Service.objects.get(external_id="BM1")
    table = ResourceType.objects.create(tenant=cabinet.tenant, name="Manicure")
    owner.patch(
        reverse("service-detail", kwargs={"pk": manicure.pk}),
        {"resource_type": table.pk},
        format="json",
    )

    rows = preview(owner)
    report = run_import(owner, chosen(rows, "unchanged"))

    assert rows[0]["resource_type"] == table.pk
    assert rows[0]["issues"] == []
    assert report["unchanged"] == 6


def test_a_changed_row_updates_its_service_by_code(owner, cabinet):
    run_import(owner, chosen(preview(owner)))
    changed = [list(row) for row in ROWS]
    changed[0][2] = "Manicure hybrydowy z odżywką"
    changed[0][4] = "130"

    rows = preview(owner, tsv(changed))
    report = run_import(owner, chosen(rows, "update", "unchanged"))

    assert (rows[0]["status"], rows[0]["changes"]) == (
        "update",
        [
            {
                "field": "name",
                "before": "Manicure hybrydowy",
                "after": "Manicure hybrydowy z odżywką",
            },
            {"field": "price", "before": "120.00", "after": "130.00"},
        ],
    )
    assert report == {"created": 0, "updated": 1, "unchanged": 5, "categories_created": 0}
    service = Service.objects.get(external_id="BM1")
    assert (service.name, service.price) == ("Manicure hybrydowy z odżywką", Decimal("130.00"))


def test_edits_made_in_zapisani_show_as_changes_the_file_would_undo(owner, cabinet):
    run_import(owner, chosen(preview(owner)))
    service = Service.objects.get(external_id="BM4")
    other = ServiceCategory.objects.create(tenant=cabinet.tenant, name="Konsultacje")
    room = ResourceType.objects.create(tenant=cabinet.tenant, name="Pokój")
    owner.patch(
        reverse("service-detail", kwargs={"pk": service.pk}),
        {
            "category": other.pk,
            "price_max": None,
            "vat_rate": "8",
            "is_online_bookable": True,
            "resource_type": room.pk,
        },
        format="json",
    )

    row = next(row for row in preview(owner) if row["external_id"] == "BM4")

    assert row["status"] == "update"
    assert {change["field"]: (change["before"], change["after"]) for change in row["changes"]} == {
        "price_max": (None, "250.00"),
        "vat_rate": ("8", "23"),
        "is_online_bookable": ("true", "false"),
        "resource_type": ("Pokój", "Gabinet kosmetologiczny"),
        "category": ("Konsultacje", "Twarz"),
    }
    # The preview lists exactly what the import saves.
    assert run_import(owner, chosen([row]))["updated"] == 1
    again = next(row for row in preview(owner) if row["external_id"] == "BM4")
    assert (again["status"], again["changes"]) == ("unchanged", [])


def test_a_service_added_by_hand_is_matched_by_category_and_name(owner, tenant_a):
    nails = ServiceCategory.objects.create(tenant=tenant_a, name="Manicure")
    by_hand = Service.objects.create(
        tenant=tenant_a, category=nails, name="manicure hybrydowy", price=Decimal(100)
    )

    rows = preview(owner)
    run_import(owner, chosen(rows))

    assert (rows[0]["status"], rows[0]["service"], rows[0]["category"]) == (
        "update",
        by_hand.pk,
        "Manicure",
    )
    by_hand.refresh_from_db()
    assert (by_hand.external_id, by_hand.price) == ("BM1", Decimal("120.00"))


def test_an_archived_category_comes_back_with_imported_services(owner, tenant_a):
    old = ServiceCategory.objects.create(tenant=tenant_a, name="Brwi", is_archived=True)

    run_import(owner, chosen(preview(owner)))

    old.refresh_from_db()
    assert not old.is_archived
    assert old.services.count() == 2


def test_the_import_refuses_clashing_rows(owner, cabinet):
    rows = chosen(preview(owner))
    same_name = [*rows, rows[0] | {"external_id": "BM99"}]
    same_code = [*rows, rows[0] | {"name": "Inna"}]

    responses = [
        owner.post(IMPORT, {"rows": same_name}, format="json"),
        owner.post(IMPORT, {"rows": same_code}, format="json"),
        owner.post(IMPORT, {"rows": []}, format="json"),
    ]

    assert [r.json() for r in responses] == [
        {
            "rows": [
                "Dwa wiersze dodają „Manicure hybrydowy” do tej samej kategorii. "
                "Odznacz jeden z nich."
            ]
        },
        {"rows": ["Dwa wiersze mają kod „BM1”. Odznacz jeden z nich."]},
        {"rows": ["Zaznacz co najmniej jeden wiersz do importu."]},
    ]
    assert not Service.objects.exists()


def test_a_name_taken_in_zapisani_stops_the_whole_import(owner, tenant_a):
    nails = ServiceCategory.objects.create(tenant=tenant_a, name="MANICURE")
    Service.objects.create(tenant=tenant_a, category=nails, name="Pedicure", price=Decimal(1))
    renamed = Service.objects.create(
        tenant=tenant_a, category=nails, name="Stara nazwa", price=Decimal(1), external_id="BM1"
    )
    rows = chosen(preview(owner))
    rows[0]["name"] = "Pedicure"

    response = owner.post(IMPORT, {"rows": rows}, format="json")

    assert (response.status_code, response.json()) == (
        400,
        {"rows": ["Kategoria „MANICURE” ma już usługę „Pedicure”."]},
    )
    assert Service.objects.count() == 2
    renamed.refresh_from_db()
    assert renamed.name == "Stara nazwa"


def test_rows_are_checked_like_the_service_form(owner, tenant_b):
    other = ResourceType.objects.create(tenant=tenant_b, name="Obcy")
    row = chosen(preview(owner))[0]

    responses = [
        owner.post(IMPORT, {"rows": [row | {"duration_minutes": 7}]}, format="json"),
        owner.post(IMPORT, {"rows": [row | {"price_max": "100.00"}]}, format="json"),
        owner.post(IMPORT, {"rows": [row | {"resource_type": other.pk}]}, format="json"),
    ]

    assert [response.status_code for response in responses] == [400] * 3
    assert responses[0].json() == {
        "rows": {"0": {"duration_minutes": ["Podaj czas w krokach co 5 minut."]}}
    }
    assert responses[1].json() == {
        "rows": {"0": {"price_max": ["Cena maksymalna musi być wyższa niż cena."]}}
    }
    assert list(responses[2].json()["rows"]["0"]) == ["resource_type"]


# --- Tenants and permissions ---------------------------------------------------------------------


def test_another_tenants_services_are_neither_matched_nor_changed(owner, tenant_b):
    category = ServiceCategory.objects.create(tenant=tenant_b, name="MANICURE")
    theirs = Service.objects.create(
        tenant=tenant_b, category=category, name="Manicure hybrydowy", price=1, external_id="BM1"
    )

    rows = preview(owner)
    run_import(owner, chosen(rows))

    assert (rows[0]["status"], rows[0]["service"]) == ("new", None)
    theirs.refresh_from_db()
    assert theirs.price == Decimal("1.00")
    assert Service.objects.filter(tenant=tenant_b).count() == 1


@pytest.mark.parametrize(
    "role, permissions, allowed",
    [
        (Role.MANAGER, None, True),
        (Role.STAFF, [Perm.MANAGE_SERVICES], True),
        (Role.RECEPTION, None, False),
        (Role.STAFF, None, False),
    ],
)
def test_importing_needs_manage_services(role, permissions, allowed, api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    previewed = client.post(PREVIEW, {"file": tsv()}, format="multipart")
    imported = client.post(IMPORT, {"rows": chosen(ROWS_AS_PREVIEW)}, format="json")

    assert (previewed.status_code, imported.status_code) == ((200, 200) if allowed else (403, 403))


ROWS_AS_PREVIEW = [
    {
        "status": "new",
        "external_id": "BM1",
        "category": "Manicure",
        "name": "Manicure hybrydowy",
        "duration_minutes": 60,
        "price": "120.00",
        "price_max": None,
        "vat_rate": "23",
        "resource_type": None,
        "description": "",
        "is_online_bookable": True,
    }
]


def test_anonymous_people_cannot_import(client):
    assert client.post(PREVIEW).status_code in (401, 403)
    assert client.post(IMPORT).status_code in (401, 403)


def test_an_import_cannot_mix_the_vat_rates_of_a_karnet(owner, cabinet, tenant_a):
    from sales.models import PackageOffer

    rows = chosen(preview(owner))
    run_import(owner, rows)
    services = list(Service.objects.order_by("pk")[:2])
    for service in services:
        service.vat_rate = "8"
        service.save()
    offer = PackageOffer.objects.create(tenant=tenant_a, name="Duet", treatments=4, price=400)
    offer.services.set(services)
    codes = {service.external_id for service in services}
    of_offer = [row | {"vat_rate": "8"} for row in rows if row["external_id"] in codes]
    one = [of_offer[0] | {"vat_rate": "23"}, of_offer[1]]

    refused = owner.post(IMPORT, {"rows": one}, format="json")

    assert "Duet" in refused.json()["rows"][0]
    assert set(Service.objects.filter(pk__in=[s.pk for s in services]).values_list("vat_rate")) == {
        ("8",)
    }
    run_import(owner, [row | {"vat_rate": "23"} for row in of_offer])
