import pytest
from django.urls import reverse

from core.models import Perm, Role
from messaging.models import MessageTemplate
from sales.tests.conftest import visit

SETTINGS_URL = reverse("messaging-settings")
TEMPLATES_URL = reverse("message-template-list")
PREVIEW_URL = reverse("message-template-preview")


def template_url(template):
    return reverse("message-template-detail", args=[template.pk])


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.mark.parametrize(
    ("role", "status"),
    [(Role.OWNER, 200), (Role.MANAGER, 200), (Role.RECEPTION, 403), (Role.STAFF, 403)],
)
def test_the_module_needs_manage_messaging(api_client_for, tenant_a, role, status):
    client = api_client_for(tenant_a, role=role)

    assert client.get(SETTINGS_URL).status_code == status
    assert client.get(TEMPLATES_URL).status_code == status
    assert client.post(PREVIEW_URL, {"channel": "sms", "text": "x"}).status_code == status


def test_the_flag_alone_is_enough(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_MESSAGING])

    assert client.get(TEMPLATES_URL).status_code == 200


def test_anonymous_users_and_users_without_a_business_are_rejected(client, api_client_for):
    assert client.get(SETTINGS_URL).status_code in (401, 403)
    assert api_client_for(None).get(SETTINGS_URL).status_code == 403


def test_settings_start_with_the_defaults_and_change_with_patch(owner):
    response = owner.get(SETTINGS_URL)

    assert response.json()["sms_part_price"] == "0.16"
    assert response.json()["reminder_timing"] == "24h"
    assert response.json()["quiet_hours_start"] == "21:00:00"

    response = owner.patch(
        SETTINGS_URL,
        {"reminder_timing": "day_before_18", "sms_sender": "SalonDemo", "salon_phone": "512"},
        format="json",
    )

    assert response.status_code == 200
    assert owner.get(SETTINGS_URL).json()["reminder_timing"] == "day_before_18"


@pytest.mark.parametrize("sender", ["Salon Łąka", "Salon_Demo", "TwelveLetter"])
def test_the_sender_name_is_what_smsapi_accepts(owner, sender):
    response = owner.patch(SETTINGS_URL, {"sms_sender": sender}, format="json")

    assert response.status_code == 400
    assert "sms_sender" in response.json()


def test_settings_belong_to_one_business(api_client_for, tenant_a, tenant_b):
    api_client_for(tenant_a).patch(SETTINGS_URL, {"salon_phone": "111"}, format="json")

    assert api_client_for(tenant_b).get(SETTINGS_URL).json()["salon_phone"] == ""


def test_every_kind_has_its_templates(owner):
    templates = owner.get(TEMPLATES_URL).json()

    both = ("reminder", "after_visit", "moved", "cancelled", "confirmation")
    assert sorted((t["kind"], t["channel"]) for t in templates) == sorted(
        [(kind, channel) for kind in both for channel in ("sms", "email")]
        + [("freed_time", "sms"), ("return_visit", "sms")]
    )
    reminder = next(t for t in templates if (t["kind"], t["channel"]) == ("reminder", "sms"))
    assert reminder["text"].startswith("Dzień dobry {imie}! Przypominamy o wizycie")


def test_a_template_changes_with_patch_and_keeps_its_history(owner, tenant_a):
    owner.get(TEMPLATES_URL)
    template = MessageTemplate.objects.get(tenant=tenant_a, kind="after_visit", channel="sms")

    response = owner.patch(
        template_url(template),
        {"text": "Dziękujemy, {imie}! {link_opinii}", "is_enabled": False, "kind": "reminder"},
        format="json",
    )

    assert response.status_code == 200
    template.refresh_from_db()
    assert (template.text, template.is_enabled, template.kind) == (
        "Dziękujemy, {imie}! {link_opinii}",
        False,
        "after_visit",
    )
    history = owner.get(reverse("message-template-history", args=[template.pk])).json()
    assert [change["field"] for change in history[0]["changes"]] == ["is_enabled", "text"]


def test_an_unknown_variable_cannot_be_saved(owner, tenant_a):
    owner.get(TEMPLATES_URL)
    template = MessageTemplate.objects.get(tenant=tenant_a, kind="reminder", channel="email")

    text = owner.patch(template_url(template), {"text": "Hej {imię}"}, format="json")
    subject = owner.patch(template_url(template), {"subject": "{termin}"}, format="json")
    empty = owner.patch(template_url(template), {"text": "  "}, format="json")

    assert text.status_code == subject.status_code == empty.status_code == 400
    assert text.json()["text"][0].startswith("Nieznane zmienne: {imię}. Dostępne: {imie}")
    assert "{termin}" in subject.json()["text"][0]


def test_templates_cannot_be_added_or_deleted(owner, tenant_a):
    owner.get(TEMPLATES_URL)
    template = MessageTemplate.objects.for_tenant(tenant_a).first()

    assert owner.post(TEMPLATES_URL, {"kind": "reminder", "channel": "sms"}).status_code == 405
    assert owner.delete(template_url(template)).status_code == 405


def test_preview_counts_what_smsapi_will_bill(owner):
    owner.patch(SETTINGS_URL, {"salon_phone": "512 000 111"}, format="json")

    response = owner.post(
        PREVIEW_URL,
        {"channel": "sms", "text": "Dzień dobry {imie}! Wizyta {data} o {godzina}: {usluga}."},
        format="json",
    )

    assert response.status_code == 200
    sample = response.json()["sample"]
    assert sample["text"] == "Dzien dobry Natalia! Wizyta wt 22.12 o 10:30: manicure hybrydowy."
    assert sample["sms"] == {
        "characters": 65,
        "parts": 1,
        "unicode_characters": [],
        "cost": "0.16",
    }
    longest = response.json()["longest"]
    assert "Aleksandra" in longest["text"]
    assert longest["sms"]["characters"] > sample["sms"]["characters"]


def test_preview_with_polish_letters_kept_counts_70_per_part(owner):
    owner.patch(SETTINGS_URL, {"strip_diacritics": False}, format="json")

    sms = owner.post(PREVIEW_URL, {"channel": "sms", "text": "ż" * 71}, format="json").json()

    assert sms["sample"]["sms"] == {
        "characters": 71,
        "parts": 2,
        "unicode_characters": ["ż"],
        "cost": "0.32",
    }


def test_preview_of_an_email_keeps_polish_letters(owner):
    response = owner.post(
        PREVIEW_URL,
        {"channel": "email", "subject": "Wizyta {data}", "text": "Cześć {imie}"},
        format="json",
    )

    assert response.json()["sample"] == {
        "subject": "Wizyta wt 22.12",
        "text": "Cześć Natalia\n\n—\nSalon A",
        "sms": None,
    }


def test_preview_rejects_unknown_variables(owner):
    response = owner.post(PREVIEW_URL, {"channel": "sms", "text": "{imie} {nope}"}, format="json")

    assert response.status_code == 400


def test_preview_uses_the_longest_names_of_this_business_only(api_client_for, tenant_a, salon):
    salon.zofia.first_name = "Maksymilianna"
    salon.zofia.save()
    visit(salon)

    other = api_client_for(salon.tenant.__class__.objects.create(name="Salon C", slug="salon-c"))
    response = other.post(PREVIEW_URL, {"channel": "sms", "text": "{imie}"}, format="json")

    assert response.json()["longest"]["text"] == "Aleksandra"
