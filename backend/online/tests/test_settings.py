"""Ustawienia > Rezerwacja online (ONL-2)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from core.models import Perm, Role
from messaging.models import MessagingSettings
from online.models import OnlineBookingSettings
from services.models import Service

pytestmark = pytest.mark.django_db

SETTINGS = reverse("online-settings")
LOGO = reverse("online-settings-logo")
TEXTS = {"terms": "Regulamin rezerwacji", "privacy_notice": "Informacja o danych"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPEG = b"\xff\xd8\xff" + b"0" * 32
WEBP = b"RIFF0000WEBP" + b"0" * 32


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def ready(salon):
    """A salon where Ania does an online manicure."""
    salon.manicure.is_online_bookable = True
    salon.manicure.save()
    salon.ania.bookable_online = True
    salon.ania.save()
    MessagingSettings.objects.create(tenant=salon.tenant, salon_address="Polna 1, Warszawa")
    return salon


def change(client, **data):
    return client.patch(SETTINGS, data, format="json")


def upload(client, content, name="logo.png"):
    file = SimpleUploadedFile(name, content, content_type="image/png")
    return client.post(LOGO, {"file": file}, format="multipart")


def test_a_new_business_starts_with_the_defaults(owner):
    response = owner.get(SETTINGS)

    assert response.status_code == 200
    assert response.json() == {
        "is_enabled": False,
        "min_notice_hours": 3,
        "max_days_ahead": 60,
        "cancel_limit_hours": 24,
        "max_open_visits": 2,
        "same_service_days": 7,
        "daily_sms_codes": 50,
        "color": "#96475A",
        "welcome_text": "",
        "privacy_notice": "",
        "terms": "",
        "page_url": "http://umow.test/salon-a",
        "missing": ["terms", "privacy_notice", "services", "people", "confirmation"],
        "logo_version": "",
    }


def test_the_settings_are_saved_with_their_history(owner, tenant_a):
    response = change(owner, min_notice_hours=0, max_days_ahead=30, color="#0f5f59", **TEXTS)

    assert response.status_code == 200
    settings = OnlineBookingSettings.objects.get(tenant=tenant_a)
    assert (settings.min_notice_hours, settings.max_days_ahead) == (0, 30)
    assert (settings.color, settings.terms) == ("#0F5F59", "Regulamin rezerwacji")
    assert settings.history.latest().history_user == owner.user


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("min_notice_hours", 169),
        ("max_days_ahead", 0),
        ("max_open_visits", 0),
        ("same_service_days", 91),
        ("daily_sms_codes", 0),
        ("color", "red"),
        ("welcome_text", "a" * 501),
    ],
)
def test_values_out_of_range_are_refused(owner, field, value):
    response = change(owner, **{field: value})

    assert response.status_code == 400
    assert list(response.json()) == [field]


def test_the_page_opens_when_everything_is_ready(owner, ready):
    response = change(owner, is_enabled=True, **TEXTS)

    assert response.status_code == 200
    assert (response.json()["is_enabled"], response.json()["missing"]) == (True, [])


def test_the_refusal_says_everything_that_is_missing(owner):
    response = change(owner, is_enabled=True, terms="  ")

    assert response.status_code == 400
    assert response.json() == {
        "is_enabled": [
            "Uzupełnij regulamin.",
            "Uzupełnij informację o danych osobowych.",
            "Wybierz co najmniej jedną usługę z czasem trwania do rezerwacji online.",
            "Włącz rezerwację online co najmniej jednej osobie.",
            "Uzupełnij dane salonu używane w SMS-ie z potwierdzeniem wizyty.",
        ]
    }
    assert owner.get(SETTINGS).json()["is_enabled"] is False


@pytest.mark.parametrize(
    ("break_it", "missing"),
    [
        (lambda salon: Service.objects.update(duration_minutes=None), "services"),
        (lambda salon: Service.objects.update(is_archived=True), "services"),
        (lambda salon: type(salon.ania).objects.update(takes_bookings=False), "people"),
        (lambda salon: type(salon.ania).objects.update(is_active=False), "people"),
        (lambda salon: salon.ania.service_links.all().delete(), "people_services"),
        (lambda salon: MessagingSettings.objects.update(salon_address=""), "confirmation"),
    ],
    ids=[
        "no length",
        "archived",
        "takes no bookings",
        "inactive",
        "does not do it",
        "no address",
    ],
)
def test_nothing_to_book_keeps_the_page_closed(owner, ready, break_it, missing):
    break_it(ready)

    response = change(owner, is_enabled=True, **TEXTS)

    assert response.status_code == 400
    assert owner.get(SETTINGS).json()["missing"] == ["terms", "privacy_notice", missing]


def test_an_open_page_keeps_its_texts_but_not_always_an_offer(owner, ready):
    change(owner, is_enabled=True, **TEXTS)

    refused = change(owner, terms="")

    assert refused.status_code == 400
    assert refused.json() == {
        "terms": ["Rezerwacja online jest włączona, więc ten tekst nie może być pusty."]
    }
    ready.ania.bookable_online = False
    ready.ania.save()
    assert change(owner, min_notice_hours=5).status_code == 200
    assert owner.get(SETTINGS).json()["missing"] == ["people"]
    assert change(owner, is_enabled=False, terms="").status_code == 200


def test_another_business_does_not_count(owner, ready, api_client_for, tenant_b):
    other = api_client_for(tenant_b)
    change(owner, welcome_text="Zapraszamy")
    upload(owner, PNG)

    assert other.get(SETTINGS).json()["welcome_text"] == ""
    assert other.get(SETTINGS).json()["missing"][2:] == [
        "services",
        "people",
        "confirmation",
    ]
    assert other.get(LOGO).status_code == 404


@pytest.mark.parametrize(
    ("content", "content_type"),
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp")],
)
def test_the_logo_is_kept_with_its_real_type(owner, tenant_a, content, content_type):
    before = owner.get(SETTINGS).json()["logo_version"]

    response = upload(owner, content, name="../moje logo.svg")

    assert response.status_code == 200
    assert response.json()["logo_version"] != before
    path = str(OnlineBookingSettings.objects.get().logo)
    assert path.startswith(f"tenants/{tenant_a.pk}/online/")
    assert "logo" not in path
    file = owner.get(LOGO)
    assert (b"".join(file), file["Content-Type"]) == (content, content_type)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "Dodaj plik JPEG, PNG lub WebP."),
        (b"%PDF-1.7", "Dodaj plik JPEG, PNG lub WebP."),
        (PNG + b"0" * 2 * 1024 * 1024, "Plik jest większy niż 2 MB."),
    ],
    ids=["svg", "pdf", "too large"],
)
def test_other_files_are_refused(owner, content, message):
    response = upload(owner, content)

    assert (response.status_code, response.json()) == (400, {"file": [message]})
    assert owner.get(LOGO).status_code == 404


def test_the_logo_can_be_removed(owner):
    upload(owner, PNG)

    response = owner.delete(LOGO)

    assert (response.status_code, response.json()["logo_version"]) == (200, "")
    assert owner.get(LOGO).status_code == 404


def test_only_manage_settings_opens_them(api_client_for, tenant_a):
    allowed = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SETTINGS])
    others = [perm for perm in Perm if perm != Perm.MANAGE_SETTINGS]
    refused = api_client_for(tenant_a, role=Role.MANAGER, permissions=others)

    assert allowed.get(SETTINGS).status_code == 200
    assert upload(allowed, PNG).status_code == 200
    answers = [
        refused.get(SETTINGS),
        change(refused, min_notice_hours=1),
        refused.get(LOGO),
        upload(refused, PNG),
        refused.delete(LOGO),
    ]
    assert [answer.status_code for answer in answers] == [403] * 5
