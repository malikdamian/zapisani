"""Templates of forms (TRT-1): versions, the check of the content, services, examples, access."""

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import Perm, Role
from messaging.templates import messaging_settings
from treatments.blocks import fill
from treatments.models import FormTemplate, FormVersion
from treatments.templates import EXAMPLES

from .conftest import CONSENT, GUARDIAN_HEALTH, HEALTH, QUESTION, TEMPLATES, template_url

pytestmark = pytest.mark.django_db

LOAD = reverse("form-template-load-examples")
SETTINGS = reverse("treatment-settings")

FIELD = {"type": "field", "id": "energy", "label": "Energia", "value": "number", "unit": "J/cm²"}


def change(client, template, **changes):
    return client.patch(template_url(template["id"]), changes, format="json")


def publish(client, template):
    return client.post(template_url(template["id"], "publish"))


def problems(response):
    assert response.status_code == 400, response.json()
    return response.json()["blocks"]


# --- Versions ------------------------------------------------------------------------------------


def test_new_template_is_a_draft(add_template):
    template = add_template()

    assert template["current"] is None
    assert template["draft"]["number"] is None
    assert template["draft"]["blocks"] == [
        QUESTION | {"details": None},
        CONSENT | {"signer": "client"},
    ]


def test_publishing_numbers_the_draft_and_says_who_approved_it(owner, add_template):
    template = add_template(published=True)

    assert template["draft"] is None
    assert template["current"]["number"] == 1
    assert template["current"]["published_at"] is not None
    assert template["current"]["published_by"] == owner.user.email


def test_changing_a_published_template_keeps_the_version_in_use(owner, add_template):
    template = add_template(published=True)
    new = QUESTION | {"text": "Czy jest Pani w ciąży lub karmi piersią?"}

    template = change(owner, template, blocks=[new, CONSENT]).json()

    assert template["current"]["number"] == 1
    assert template["current"]["blocks"][0]["text"] == QUESTION["text"]
    assert template["draft"]["blocks"][0]["text"] == new["text"]

    template = publish(owner, template).json()

    assert template["current"]["number"] == 2
    assert template["current"]["blocks"][0]["text"] == new["text"]
    assert template["draft"] is None
    first = FormVersion.objects.get(template_id=template["id"], number=1)
    assert first.blocks[0]["text"] == QUESTION["text"]


def test_draft_is_changed_in_place(owner, add_template):
    template = add_template()

    change(owner, template, blocks=[CONSENT])
    change(owner, template, blocks=[QUESTION, CONSENT])

    assert FormVersion.objects.filter(template_id=template["id"]).count() == 1


def test_going_back_to_the_version_in_use_drops_the_draft(owner, add_template):
    template = add_template(published=True)
    in_use = template["current"]["blocks"]
    change(owner, template, blocks=[CONSENT])

    template = change(owner, template, blocks=in_use).json()

    assert template["draft"] is None
    assert template["current"]["number"] == 1


def test_nothing_to_approve(owner, add_template):
    template = add_template(published=True)

    response = publish(owner, template)

    assert response.status_code == 400
    assert response.json()["detail"] == "Nie ma zmian do zatwierdzenia."


def test_archived_template_is_not_approved(owner, add_template):
    template = add_template(is_archived=True)

    assert publish(owner, template).status_code == 400


def test_published_version_cannot_be_changed(add_template):
    template = add_template(published=True)
    version = FormVersion.objects.get(template_id=template["id"])
    version.blocks = []

    with pytest.raises(ValueError, match="cannot be changed"):
        version.save()


def test_database_allows_one_draft(tenant_a, add_template):
    template = add_template()

    with pytest.raises(IntegrityError), transaction.atomic():
        FormVersion.objects.create(tenant=tenant_a, template_id=template["id"])


def test_kind_cannot_be_changed(owner, add_template):
    response = change(owner, add_template(), kind="record")

    assert response.json() == {"kind": ["Nie można zmienić rodzaju karty."]}


def test_name_is_taken_only_within_a_kind(owner, add_template):
    template = add_template()

    response = owner.post(TEMPLATES, {"kind": "consent", "name": "epilacja LASEROWA"})
    assert response.json() == {"name": ["Karta o tej nazwie już istnieje."]}

    assert owner.post(TEMPLATES, {"kind": "record", "name": template["name"]}).status_code == 201
    assert change(owner, template, is_archived=True).status_code == 200
    assert owner.post(TEMPLATES, {"kind": "consent", "name": template["name"]}).status_code == 201
    # The old one cannot come back under a name that is taken.
    assert change(owner, template, is_archived=False).status_code == 400


# --- Content -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("block", "problem"),
    [
        (QUESTION | {"text": "  "}, "Pytanie 1: Wpisz pytanie."),
        (QUESTION | {"flag": "maybe"}, "Pytanie 1: Wybierz jedną z opcji."),
        (QUESTION | {"id": "Ciąża"}, "Pytanie 1: Identyfikator jest nieprawidłowy."),
        (QUESTION | {"text": 5}, "Pytanie 1: Tekst jest nieprawidłowy."),
        (
            QUESTION | {"text": "a" * 501},
            "Pytanie 1: Tekst może mieć do 500 znaków.",
        ),
        (CONSENT | {"text": ""}, "Oświadczenie 1: Wpisz oświadczenie."),
        (CONSENT | {"required": "tak"}, "Oświadczenie 1: Wybierz jedną z opcji."),
        (
            CONSENT | {"signer": "guardian"},
            "Oświadczenie 1: Oświadczenia rodzica należą do wspólnej części.",
        ),
        (
            {"type": "advice", "id": "after", "when": "after", "items": [" "]},
            "Zalecenia 1: Dodaj co najmniej jedno zalecenie.",
        ),
        ({"type": "text", "id": "about"}, "Tekst 1: Wpisz tekst."),
        (
            {"type": "text", "id": "about", "text": "Zapraszamy do {salonu}"},
            "Tekst 1: Nie znamy pola {salonu}. Dostępne: {salon}, {adres_salonu}, "
            "{telefon_salonu}, {zabieg}, {okres_przechowywania}.",
        ),
    ],
)
def test_message_names_the_wrong_block(owner, block, problem):
    response = owner.post(
        TEMPLATES, {"kind": "consent", "name": "Laser", "blocks": [block]}, format="json"
    )

    assert problems(response) == [problem]
    assert not FormTemplate.objects.exists()


def test_every_wrong_block_is_named_by_its_place_among_blocks_of_its_type(owner):
    blocks = [
        QUESTION,
        CONSENT,
        QUESTION | {"id": "allergies", "text": ""},
        QUESTION | {"text": "Drugi raz to samo"},
    ]

    response = owner.post(
        TEMPLATES, {"kind": "consent", "name": "Laser", "blocks": blocks}, format="json"
    )

    assert problems(response) == [
        "Pytanie 2: Wpisz pytanie.",
        "Pytanie 3: Inny element ma ten sam identyfikator.",
    ]


@pytest.mark.parametrize(
    ("field", "problem"),
    [
        (FIELD | {"label": ""}, "Pole 1: Wpisz nazwę."),
        (FIELD | {"value": "date"}, "Pole 1: Wybierz jedną z opcji."),
        (FIELD | {"value": "choice", "choices": ["I"]}, "Pole 1: Dodaj co najmniej dwie opcje."),
        (
            FIELD | {"value": "choice", "choices": ["I", "I"]},
            "Pole 1: Każda opcja może być na liście tylko raz.",
        ),
    ],
)
def test_fields_of_a_record_are_checked(owner, field, problem):
    response = owner.post(
        TEMPLATES, {"kind": "record", "name": "Laser", "blocks": [field]}, format="json"
    )

    assert problems(response) == [problem]


def test_only_one_field_tells_records_apart(owner):
    blocks = [FIELD | {"match": True}, FIELD | {"id": "area", "match": True}]

    response = owner.post(
        TEMPLATES, {"kind": "record", "name": "Laser", "blocks": blocks}, format="json"
    )

    assert problems(response) == ["Tylko jedno pole może rozróżniać zapisy."]


@pytest.mark.parametrize(
    ("kind", "block"), [("record", QUESTION), ("consent", FIELD), ("common", QUESTION)]
)
def test_each_kind_has_its_own_blocks(owner, kind, block):
    response = owner.post(TEMPLATES, {"kind": kind, "name": "X", "blocks": [block]}, format="json")

    assert problems(response) == ["Ta karta nie może mieć takiego elementu."]


def test_content_that_is_not_a_list_of_blocks_is_refused(owner):
    for blocks in ("tekst", {"a": 1}, ["tekst"], [QUESTION] * 101):
        response = owner.post(
            TEMPLATES, {"kind": "consent", "name": "Laser", "blocks": blocks}, format="json"
        )
        assert len(problems(response)) == 1


def test_only_known_parts_of_a_block_are_stored(add_template):
    template = add_template(blocks=[CONSENT | {"text": "  Zgadzam się. ", "onclick": "x"}])

    assert template["draft"]["blocks"] == [CONSENT | {"text": "Zgadzam się.", "signer": "client"}]


def test_identifier_keeps_its_type_in_the_next_version(owner, add_template):
    template = add_template(published=True)

    response = change(owner, template, blocks=[CONSENT | {"id": "pregnancy"}])

    assert problems(response) == ["Oświadczenie 1: Identyfikator należy do elementu innego typu."]


@pytest.mark.parametrize(
    ("kind", "blocks", "problem"),
    [
        ("consent", [QUESTION], "Dodaj co najmniej jedno wymagane oświadczenie."),
        (
            "consent",
            [CONSENT | {"required": False}],
            "Dodaj co najmniej jedno wymagane oświadczenie.",
        ),
        ("record", [], "Dodaj co najmniej jedno pole."),
    ],
)
def test_incomplete_form_can_be_saved_but_not_approved(owner, add_template, kind, blocks, problem):
    template = add_template(kind=kind, blocks=blocks)

    assert problems(publish(owner, template)) == [problem]


@pytest.mark.parametrize(
    "blocks",
    [
        [],
        [HEALTH],
        [HEALTH | {"required": False}, GUARDIAN_HEALTH],
        [HEALTH, GUARDIAN_HEALTH | {"signer": "client"}],
    ],
)
def test_common_part_needs_both_consents_to_store_health_information(owner, add_template, blocks):
    template = add_template(kind="common", name="Wspólna część", blocks=blocks)

    assert "zgód na zapisanie informacji o zdrowiu" in problems(publish(owner, template))[0]


def test_a_text_that_uses_empty_salon_data_is_not_approved(owner, fill_salon_data, add_template):
    text = {"type": "text", "id": "privacy", "text": "Dane ma {salon}, {adres_salonu}."}
    template = add_template(
        kind="common", name="Wspólna część", blocks=[text, HEALTH, GUARDIAN_HEALTH]
    )

    response = publish(owner, template)

    assert response.status_code == 400
    assert response.json()["detail"] == "Brak w ustawieniach wiadomości: adres salonu."

    fill_salon_data(phone="")

    assert publish(owner, template).status_code == 200


def test_common_part_with_both_consents_is_approved(add_template):
    template = add_template(
        kind="common", name="Wspólna część", blocks=[HEALTH, GUARDIAN_HEALTH], published=True
    )

    assert template["current"]["number"] == 1


def test_business_has_one_common_part_and_it_stays(owner, add_template, price_list):
    template = add_template(kind="common", name="Wspólna część", blocks=[HEALTH])

    second = owner.post(TEMPLATES, {"kind": "common", "name": "Druga"})
    assert second.json() == {"kind": ["Wspólna część już istnieje."]}
    assert change(owner, template, is_archived=True).status_code == 400
    assert change(owner, template, services=[price_list.legs.pk]).status_code == 400


def test_placeholders_are_filled_in():
    assert fill("{salon}: {zabieg}", {"salon": "Salon A"}) == "Salon A: {zabieg}"


# --- Services ------------------------------------------------------------------------------------


def test_form_for_a_whole_category(add_template, price_list):
    services = list(price_list.laser.services.values_list("pk", flat=True))

    template = add_template(services=services)

    assert sorted(template["services"]) == sorted(services)


def test_service_has_one_form_of_each_kind(owner, add_template, price_list):
    legs = price_list.legs.pk
    laser = add_template(services=[legs])

    response = owner.post(
        TEMPLATES,
        {"kind": "consent", "name": "RF", "services": [legs, price_list.henna.pk]},
        format="json",
    )
    assert response.json() == {
        "services": ["Te usługi mają już inną kartę: Laser łydki (Epilacja laserowa)."]
    }
    assert not FormTemplate.objects.filter(name="RF").exists()

    add_template(kind="record", blocks=[FIELD], services=[legs])
    assert change(owner, laser, services=[legs, price_list.armpits.pk]).status_code == 200


def test_archived_form_frees_its_services(owner, add_template, price_list):
    legs = price_list.legs.pk
    old = add_template(services=[legs])
    change(owner, old, is_archived=True)
    add_template(name="Nowa", services=[legs])

    response = change(owner, old, is_archived=False)

    assert "Laser łydki (Nowa)" in response.json()["services"][0]
    assert FormTemplate.objects.get(pk=old["id"]).is_archived


def test_archived_service_can_stay_but_not_be_added(owner, add_template, price_list):
    template = add_template(services=[price_list.legs.pk])
    for service in (price_list.legs, price_list.henna):
        service.is_archived = True
        service.save()

    assert change(owner, template, services=[price_list.legs.pk]).status_code == 200
    response = change(owner, template, services=[price_list.legs.pk, price_list.henna.pk])
    assert response.json() == {"services": ["Henna brwi jest w archiwum."]}


# --- Examples ------------------------------------------------------------------------------------


def test_examples_are_drafts_marked_as_examples(owner):
    templates = owner.post(LOAD).json()

    assert [(template["kind"], template["name"]) for template in templates] == [
        ("common", "Wspólna część każdej karty"),
        ("consent", "Epilacja laserowa"),
        ("consent", "Henna i laminacja brwi lub rzęs"),
        ("consent", "RF mikroigłowa"),
        ("consent", "Zabieg na twarz z kwasami"),
        ("record", "Brwi i rzęsy"),
        ("record", "Epilacja laserowa"),
        ("record", "RF mikroigłowa"),
        ("record", "Zabieg z kwasami"),
    ]
    assert all(template["is_example"] and not template["current"] for template in templates)


def test_every_example_can_be_approved(owner, fill_salon_data):
    fill_salon_data()
    for template in owner.post(LOAD).json():
        approved = publish(owner, template)
        assert approved.status_code == 200, approved.json()
        assert approved.json()["is_example"] is False


def test_loading_examples_twice_adds_nothing(owner):
    first = owner.post(LOAD).json()
    change(owner, first[1], name="Laser")
    change(owner, first[2], is_archived=True)

    owner.post(LOAD)

    assert FormTemplate.objects.count() == len(first)
    assert FormVersion.objects.count() == len(first)


def test_examples_leave_the_salons_own_forms_alone(owner, add_template):
    own = add_template()
    common = add_template(kind="common", name="Nasza część", blocks=[HEALTH])

    templates = owner.post(LOAD).json()

    assert [t["id"] for t in templates if t["kind"] == "common"] == [common["id"]]
    lasers = [t for t in templates if (t["kind"], t["name"]) == ("consent", own["name"])]
    assert [t["id"] for t in lasers] == [own["id"]]
    assert not lasers[0]["is_example"]


def test_examples_file_is_not_left_out_of_the_app():
    assert EXAMPLES.is_file()


# --- Access --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("permissions", "read", "consent", "common"),
    [
        ([Perm.MANAGE_SERVICES], 200, 200, 403),
        ([Perm.MANAGE_SETTINGS], 200, 403, 200),
        ([Perm.TREATMENT_RECORDS, Perm.VIEW_ALL_BOOKINGS], 403, 403, 403),
        ([], 403, 403, 403),
    ],
)
def test_who_reads_and_changes_forms(
    api_client_for, tenant_a, add_template, permissions, read, consent, common
):
    forms = {
        "consent": (add_template(), consent),
        "common": (
            add_template(kind="common", name="Wspólna", blocks=[HEALTH, GUARDIAN_HEALTH]),
            common,
        ),
    }
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=permissions)

    assert client.get(TEMPLATES).status_code == read
    for template, status in forms.values():
        assert client.get(template_url(template["id"])).status_code == read
        assert change(client, template, name=template["name"]).status_code == status
        assert publish(client, template).status_code == status


def test_who_adds_forms(api_client_for, tenant_a):
    services = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SERVICES])
    settings = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SETTINGS])

    assert services.post(TEMPLATES, {"kind": "common", "name": "A"}).status_code == 403
    assert services.post(TEMPLATES, {"kind": "consent", "name": "A"}).status_code == 201
    assert settings.post(TEMPLATES, {"kind": "consent", "name": "B"}).status_code == 403
    assert settings.post(TEMPLATES, {"kind": "common", "name": "B"}).status_code == 201
    assert settings.post(LOAD).status_code == 403
    assert services.post(LOAD).status_code == 200


def test_forms_of_another_salon_stay_apart(api_client_for, owner, tenant_b, price_list):
    other = api_client_for(tenant_b)
    owner.post(LOAD)

    assert other.get(TEMPLATES).json() == []
    assert len(other.post(LOAD).json()) == len(owner.get(TEMPLATES).json())
    response = other.post(
        TEMPLATES,
        {"kind": "consent", "name": "X", "services": [price_list.legs.pk]},
        format="json",
    )
    assert response.status_code == 400


def test_list_needs_the_same_queries_for_any_number_of_forms(owner, add_template, price_list):
    def queries():
        with CaptureQueriesContext(
            connection,
        ) as captured:
            assert owner.get(TEMPLATES).status_code == 200
        return len(captured)

    add_template(services=[price_list.legs.pk], published=True)
    one = queries()
    owner.post(LOAD)

    assert queries() == one


# --- Settings ------------------------------------------------------------------------------------


def test_placeholders_come_from_the_salons_data(owner, tenant_a):
    settings = messaging_settings(tenant_a)
    settings.salon_phone = "221234567"
    settings.save()

    assert owner.get(SETTINGS).json() == {
        "retention_years": 6,
        "has_signing_pin": False,
        "placeholders": {
            "salon": "Salon A",
            "adres_salonu": "",
            "telefon_salonu": "221234567",
            "okres_przechowywania": "6 lat od ostatniej wizyty",
        },
    }


@pytest.mark.parametrize(("years", "text"), [(1, "1 rok"), (3, "3 lata"), (12, "12 lat")])
def test_retention_time_reads_well(owner, years, text):
    response = owner.patch(SETTINGS, {"retention_years": years})

    placeholders = response.json()["placeholders"]
    assert placeholders["okres_przechowywania"] == f"{text} od ostatniej wizyty"


def test_retention_time_has_limits(owner):
    assert owner.patch(SETTINGS, {"retention_years": 0}).status_code == 400
    assert owner.patch(SETTINGS, {"retention_years": 31}).status_code == 400


def test_who_changes_the_settings(api_client_for, tenant_a, tenant_b):
    services = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SERVICES])
    settings = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_SETTINGS])
    staff = api_client_for(tenant_a, role=Role.STAFF)

    assert services.get(SETTINGS).status_code == 200
    assert services.patch(SETTINGS, {"retention_years": 10}).status_code == 403
    assert settings.patch(SETTINGS, {"retention_years": 10}).status_code == 200
    assert staff.get(SETTINGS).status_code == 403
    assert api_client_for(tenant_b).get(SETTINGS).json()["retention_years"] == 6
