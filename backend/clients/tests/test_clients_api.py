import csv
import io

import pytest
from django.urls import reverse

from clients.models import Client, ClientConsent, ClientSource, ClientTag
from core.models import Perm, Role

pytestmark = pytest.mark.django_db

CLIENTS = "client-list"
TAGS = "client-tag-list"
SOURCES = "client-source-list"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def staff(api_client_for, tenant_a):
    """A staff member with manage_clients switched on."""
    return api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_CLIENTS])


@pytest.fixture
def viewer(api_client_for, tenant_a):
    """Sees every client, without manage_clients and export_data."""
    return api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_ALL_BOOKINGS])


def detail(item, action="detail", name="client") -> str:
    return reverse(f"{name}-{action}", kwargs={"pk": item.pk})


def make_client(tenant, first_name="Zofia", **fields) -> Client:
    fields.setdefault("phone", "+48601234567")
    return Client.objects.create(tenant=tenant, first_name=first_name, **fields)


def add(client, **data):
    return client.post(reverse(CLIENTS), {"first_name": "Zofia", **data}, format="json")


def names(response) -> list[str]:
    return [f"{row['first_name']} {row['last_name']}".strip() for row in response.json()["results"]]


def consents(response) -> dict[tuple[str, str], bool]:
    return {(c["channel"], c["purpose"]): c["granted"] for c in response.json()["consents"]}


# --- Permissions -------------------------------------------------------------------------------


def test_staff_add_and_edit_clients(staff):
    response = add(staff, phone="601 234 567")
    assert response.status_code == 201

    client = Client.objects.get(pk=response.json()["id"])
    response = staff.patch(detail(client), {"alert": "Uczulenie na lateks"}, format="json")
    assert response.status_code == 200


def test_by_default_staff_read_no_clients(api_client_for, tenant_a):
    client = make_client(tenant_a)
    staff = api_client_for(tenant_a, role=Role.STAFF)
    books = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_OWN_BOOKINGS])

    for api in (staff, books):
        assert api.get(reverse(CLIENTS)).status_code == 403
        assert api.get(detail(client)).status_code == 403
        assert api.get(detail(client, "history")).status_code == 403
        assert api.get(detail(client, "consent-history")).status_code == 403
        assert api.get(reverse("client-duplicates")).status_code == 403


def test_without_manage_clients_a_person_only_reads(viewer, tenant_a):
    client = make_client(tenant_a, alert="Uczulenie na lateks")
    tag = ClientTag.objects.create(tenant=tenant_a, name="VIP")

    assert viewer.get(reverse(CLIENTS)).status_code == 200
    assert viewer.get(detail(client)).json()["alert"] == "Uczulenie na lateks"
    assert viewer.get(detail(client, "history")).status_code == 200
    assert viewer.get(detail(client, "consent-history")).status_code == 200
    assert viewer.get(reverse(TAGS)).status_code == 200
    assert add(viewer, phone="601234567").status_code == 403
    assert viewer.patch(detail(client), {"notes": "x"}, format="json").status_code == 403
    bulk = {"ids": [client.pk], "action": "add_tag", "tag": tag.pk}
    assert viewer.post(reverse("client-bulk"), bulk, format="json").status_code == 403
    assert viewer.post(reverse(TAGS), {"name": "Nowy"}, format="json").status_code == 403


def test_the_export_needs_export_data(staff, owner):
    assert staff.get(reverse("client-export")).status_code == 403
    assert owner.get(reverse("client-export")).status_code == 200


def test_sources_are_a_dictionary_of_the_settings(staff, owner):
    assert staff.get(reverse(SOURCES)).status_code == 200
    assert staff.post(reverse(SOURCES), {"name": "Instagram"}, format="json").status_code == 403
    assert owner.post(reverse(SOURCES), {"name": "Instagram"}, format="json").status_code == 201


# --- Adding and editing ------------------------------------------------------------------------


def test_a_new_client_with_her_phone_and_consents(owner, tenant_a):
    response = add(
        owner,
        last_name="Lis",
        phone="601-234-567",
        email=" Zofia.Lis@Example.com ",
        consents=[
            {"channel": "sms", "purpose": "notifications", "granted": True},
            {"channel": "sms", "purpose": "marketing", "granted": False},
        ],
    )

    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["phone"] == "+48601234567"
    assert body["email"] == "zofia.lis@example.com"
    assert body["referred_by_client"] is None
    assert consents(response) == {
        ("sms", "notifications"): True,
        ("sms", "marketing"): False,
        ("email", "notifications"): False,
        ("email", "marketing"): False,
    }
    sms = body["consents"][0]
    assert sms["source"] == "reception"
    assert sms["recorded_by"]["email"] == owner.user.email
    never_asked = body["consents"][2]
    assert never_asked["recorded_at"] is None
    assert never_asked["source"] == ""
    assert ClientConsent.objects.filter(client_id=body["id"]).count() == 2


def test_a_client_needs_a_first_name_and_a_phone_or_an_e_mail(owner):
    assert add(owner, first_name="", phone="601234567").json().keys() == {"first_name"}
    response = add(owner)
    assert response.status_code == 400
    assert response.json() == {"phone": ["Podaj numer telefonu lub adres e-mail."]}
    assert add(owner, email="zofia@example.com").status_code == 201


@pytest.mark.parametrize("phone", ["60123456", "tel. 601", "123123123"])
def test_a_phone_must_be_a_number_and_the_placeholder_is_no_phone(owner, phone):
    response = add(owner, phone=phone)

    assert response.status_code == 400
    assert response.json().keys() == {"phone"}


@pytest.mark.parametrize(
    ("birthday", "valid"),
    [
        ({"birth_day": 14, "birth_month": 3}, True),
        ({"birth_day": 29, "birth_month": 2}, True),
        ({"birth_day": 29, "birth_month": 2, "birth_year": 1996}, True),
        ({"birth_day": 29, "birth_month": 2, "birth_year": 1997}, False),
        ({"birth_day": 31, "birth_month": 4}, False),
        ({"birth_day": 14}, False),
        ({"birth_month": 3, "birth_year": 1990}, False),
        ({"birth_day": 0, "birth_month": 3}, False),
        ({"birth_day": 1, "birth_month": 13}, False),
    ],
)
def test_the_birthday_needs_a_real_day_and_month(owner, birthday, valid):
    response = add(owner, phone="601234567", **birthday)

    assert response.status_code == (201 if valid else 400), response.json()


def test_discounts_are_percentages(owner):
    assert add(owner, phone="601234567", service_discount_pct="10").status_code == 201
    response = add(owner, phone="601234568", product_discount_pct="100.01")
    assert response.json().keys() == {"product_discount_pct"}


def test_changed_consents_add_rows_and_the_same_answer_adds_none(owner, tenant_a):
    client = add(
        owner,
        phone="601234567",
        consents=[{"channel": "email", "purpose": "marketing", "granted": True}],
    ).json()
    url = reverse("client-detail", kwargs={"pk": client["id"]})

    owner.patch(
        url,
        {"consents": [{"channel": "email", "purpose": "marketing", "granted": True}]},
        format="json",
    )
    response = owner.patch(
        url,
        {"consents": [{"channel": "email", "purpose": "marketing", "granted": False}]},
        format="json",
    )

    assert consents(response)[("email", "marketing")] is False
    history = owner.get(reverse("client-consent-history", kwargs={"pk": client["id"]})).json()
    assert [(row["purpose"], row["granted"]) for row in history] == [
        ("marketing", False),
        ("marketing", True),
    ]


def test_each_consent_is_answered_once_per_request(owner):
    answer = {"channel": "sms", "purpose": "marketing", "granted": True}

    response = add(owner, phone="601234567", consents=[answer, answer | {"granted": False}])

    assert response.json().keys() == {"consents"}


def test_imported_consents_keep_their_source(owner):
    answer = {"channel": "sms", "purpose": "notifications", "granted": True, "source": "form"}

    response = add(owner, phone="601234567", consents=[answer])

    assert response.json()["consents"][0]["source"] == "form"


def test_tags_sources_and_who_referred_her(owner, tenant_a):
    regular = ClientTag.objects.create(tenant=tenant_a, name="Stała klientka")
    instagram = ClientSource.objects.create(tenant=tenant_a, name="Instagram")
    iwona = make_client(tenant_a, "Iwona", last_name="Pawlak")

    response = add(
        owner,
        phone="601234567",
        tags=[regular.pk],
        referral_source=instagram.pk,
        referred_by=iwona.pk,
    )

    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["tags"] == [regular.pk]
    assert body["referred_by_client"] == {
        "id": iwona.pk,
        "first_name": "Iwona",
        "last_name": "Pawlak",
    }


def test_archived_tags_and_sources_cannot_be_chosen_again(owner, tenant_a):
    old_tag = ClientTag.objects.create(tenant=tenant_a, name="Stara", is_archived=True)
    old_source = ClientSource.objects.create(tenant=tenant_a, name="Ulotka", is_archived=True)

    assert add(owner, phone="601234567", tags=[old_tag.pk]).json().keys() == {"tags"}
    response = add(owner, phone="601234567", referral_source=old_source.pk)
    assert response.json().keys() == {"referral_source"}


def test_a_client_who_still_has_an_archived_tag_keeps_it(owner, tenant_a):
    tag = ClientTag.objects.create(tenant=tenant_a, name="Stara")
    client = make_client(tenant_a)
    client.tags.add(tag)
    tag.is_archived = True
    tag.save()

    response = owner.patch(detail(client), {"tags": [tag.pk], "notes": "x"}, format="json")

    assert response.status_code == 200


def test_a_client_cannot_refer_herself(owner, tenant_a):
    client = make_client(tenant_a)

    response = owner.patch(detail(client), {"referred_by": client.pk}, format="json")

    assert response.json().keys() == {"referred_by"}


def test_records_of_another_business_cannot_be_linked(owner, tenant_a, tenant_b):
    other_tag = ClientTag.objects.create(tenant=tenant_b, name="VIP")
    other_client = make_client(tenant_b)

    response = add(owner, phone="601234567", tags=[other_tag.pk], referred_by=other_client.pk)

    assert response.json().keys() == {"tags", "referred_by"}


def test_imported_fields_are_read_only(owner, tenant_a):
    client = make_client(tenant_a, external_id="10482")

    owner.patch(detail(client), {"external_id": "1", "merged_into": None}, format="json")

    client.refresh_from_db()
    assert client.external_id == "10482"


def test_archive_and_restore_a_client(owner, tenant_a):
    client = make_client(tenant_a)

    assert owner.patch(detail(client), {"is_archived": True}, format="json").status_code == 200
    assert owner.patch(detail(client), {"is_archived": False}, format="json").status_code == 200


def test_a_merged_client_cannot_be_restored(owner, tenant_a):
    kept = make_client(tenant_a)
    merged = make_client(tenant_a, is_archived=True, merged_into=kept)

    response = owner.patch(detail(merged), {"is_archived": False}, format="json")

    assert response.json().keys() == {"is_archived"}


def test_the_history_shows_who_changed_the_alert(owner, tenant_a):
    client = add(owner, phone="601234567").json()
    url = reverse("client-detail", kwargs={"pk": client["id"]})
    owner.patch(url, {"alert": "Uczulenie na lateks"}, format="json")

    entries = owner.get(reverse("client-history", kwargs={"pk": client["id"]})).json()

    assert entries[0]["user"]["email"] == owner.user.email
    assert [(c["label"], c["new"]) for c in entries[0]["changes"]] == [
        ("Ważna informacja", "Uczulenie na lateks")
    ]


# --- The same phone ----------------------------------------------------------------------------


def test_the_same_phone_is_a_warning_not_an_error(owner, tenant_a):
    zofia = make_client(tenant_a, "Zofia", last_name="Lis")
    make_client(tenant_a, "Ola", is_archived=True)

    response = add(owner, first_name="Paulina", last_name="Kos", phone="601 234 567")

    assert response.status_code == 201
    assert response.json()["same_phone"] == [
        {"id": zofia.pk, "first_name": "Zofia", "last_name": "Lis"}
    ]


def test_the_list_marks_clients_sharing_a_phone(owner, tenant_a):
    zofia = make_client(tenant_a, "Zofia")
    paulina = make_client(tenant_a, "Paulina")
    make_client(tenant_a, "Ewa", phone="")

    rows = {
        row["first_name"]: row["same_phone"]
        for row in owner.get(reverse(CLIENTS)).json()["results"]
    }

    assert [other["id"] for other in rows["Zofia"]] == [paulina.pk]
    assert [other["id"] for other in rows["Paulina"]] == [zofia.pk]
    assert rows["Ewa"] == []


def test_the_form_finds_a_phone_before_saving(owner, tenant_a):
    make_client(tenant_a, "Zofia")

    response = owner.get(reverse(CLIENTS), {"phone": "601 234 567"})

    assert names(response) == ["Zofia"]
    assert owner.get(reverse(CLIENTS), {"phone": "601 2"}).json()["results"] == []


# --- Search, filters, order and pages ----------------------------------------------------------


@pytest.fixture
def base(tenant_a):
    lucja = make_client(tenant_a, "Łucja", last_name="Żak", phone="+48601234567")
    make_client(tenant_a, "Marta", last_name="Kowalczyk", phone="+48512880431")
    make_client(tenant_a, "Zofia", last_name="Lis", phone="", email="zofia.lis@example.com")
    return lucja


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("lucja", ["Łucja Żak"]),
        ("ŁUCJA", ["Łucja Żak"]),
        ("zak lucja", ["Łucja Żak"]),
        ("kowal", ["Marta Kowalczyk"]),
        ("601 2", ["Łucja Żak"]),
        ("4567", ["Łucja Żak"]),
        ("+48 512", ["Marta Kowalczyk"]),
        ("zofia.lis@", ["Zofia Lis"]),
        ("example", ["Zofia Lis"]),
        ("ola", []),
        ("999", []),
    ],
)
def test_search_ignores_case_polish_characters_and_finds_phone_fragments(owner, base, query, found):
    assert names(owner.get(reverse(CLIENTS), {"search": query})) == found


def test_filters_by_tags_alert_and_archive(owner, tenant_a, base):
    vip = ClientTag.objects.create(tenant=tenant_a, name="VIP")
    laser = ClientTag.objects.create(tenant=tenant_a, name="Laser")
    marta = Client.objects.get(first_name="Marta")
    marta.tags.add(vip, laser)
    base.tags.add(vip)
    base.alert = "Cukrzyca"
    base.save()
    zofia = Client.objects.get(first_name="Zofia")
    zofia.is_archived = True
    zofia.save()

    def found(**query):
        return names(owner.get(reverse(CLIENTS), query))

    assert found(tag=[vip.pk]) == ["Marta Kowalczyk", "Łucja Żak"]
    assert found(tag=[vip.pk, laser.pk]) == ["Marta Kowalczyk"]
    assert found(has_alert="true") == ["Łucja Żak"]
    assert found(has_alert="false") == ["Marta Kowalczyk", "Zofia Lis"]
    assert found(is_archived="true") == ["Zofia Lis"]
    assert found(ids=f"{marta.pk},{zofia.pk}") == ["Marta Kowalczyk", "Zofia Lis"]


def test_clients_are_listed_by_last_name_in_pages(owner, tenant_a, base):
    response = owner.get(reverse(CLIENTS), {"page_size": 2})

    assert response.json()["count"] == 3
    assert names(response) == ["Marta Kowalczyk", "Zofia Lis"]
    assert names(owner.get(reverse(CLIENTS), {"page_size": 2, "page": 2})) == ["Łucja Żak"]
    newest_first = owner.get(reverse(CLIENTS), {"ordering": "-created_at"})
    assert names(newest_first) == ["Zofia Lis", "Marta Kowalczyk", "Łucja Żak"]


# --- Bulk actions ------------------------------------------------------------------------------


def bulk(client, ids, action, **data):
    return client.post(
        reverse("client-bulk"), {"ids": ids, "action": action, **data}, format="json"
    )


def test_bulk_tags_and_archive(owner, tenant_a, base):
    vip = ClientTag.objects.create(tenant=tenant_a, name="VIP")
    marta = Client.objects.get(first_name="Marta")
    ids = [base.pk, marta.pk]

    assert bulk(owner, ids, "add_tag", tag=vip.pk).status_code == 204
    assert set(vip.clients.values_list("pk", flat=True)) == set(ids)
    assert bulk(owner, [marta.pk], "remove_tag", tag=vip.pk).status_code == 204
    assert list(vip.clients.values_list("pk", flat=True)) == [base.pk]

    assert bulk(owner, ids, "archive").status_code == 204
    assert Client.objects.filter(pk__in=ids, is_archived=True).count() == 2
    entries = owner.get(detail(marta, "history")).json()
    assert entries[0]["changes"][0]["new"] == "Tak"
    assert bulk(owner, ids, "restore").status_code == 204
    assert Client.objects.filter(pk__in=ids, is_archived=False).count() == 2


def test_bulk_changes_all_clients_or_none(owner, tenant_a, tenant_b, base):
    other = make_client(tenant_b)

    response = bulk(owner, [base.pk, other.pk], "archive")

    assert response.status_code == 400
    assert not Client.objects.filter(is_archived=True).exists()


def test_bulk_tag_actions_need_an_active_tag(owner, tenant_a, base):
    old = ClientTag.objects.create(tenant=tenant_a, name="Stara", is_archived=True)

    assert bulk(owner, [base.pk], "add_tag").json().keys() == {"tag"}
    assert bulk(owner, [base.pk], "add_tag", tag=old.pk).json().keys() == {"tag"}
    assert bulk(owner, [base.pk], "remove_tag", tag=old.pk).status_code == 204


def test_merged_clients_are_not_restored_in_bulk(owner, tenant_a, base):
    merged = make_client(tenant_a, is_archived=True, merged_into=base)

    assert bulk(owner, [merged.pk], "restore").status_code == 400


# --- Export ------------------------------------------------------------------------------------


def test_the_filter_by_the_sms_marketing_consent(owner, tenant_a):
    answers = {
        "Zgoda": [("sms", "marketing", True)],
        "Odmowa": [("sms", "marketing", False)],
        "Wycofana": [("sms", "marketing", True), ("sms", "marketing", False)],
        "Wróciła": [("sms", "marketing", False), ("sms", "marketing", True)],
        "Inne zgody": [("sms", "notifications", True), ("email", "marketing", True)],
        "Niepytana": [],
    }
    for name, given in answers.items():
        client = Client.objects.create(tenant=tenant_a, first_name=name)
        for channel, purpose, granted in given:
            ClientConsent.objects.create(
                tenant=tenant_a,
                client=client,
                channel=channel,
                purpose=purpose,
                granted=granted,
                source="reception",
            )

    def found(value):
        rows = owner.get(reverse(CLIENTS), {"sms_marketing": value}).json()["results"]
        return {row["first_name"] for row in rows}

    assert found("true") == {"Zgoda", "Wróciła"}
    assert found("false") == {"Odmowa", "Wycofana", "Inne zgody", "Niepytana"}
    csv = owner.get(reverse("client-export"), {"sms_marketing": "true"}).content.decode()
    assert "Wróciła" in csv
    assert "Odmowa" not in csv


def test_the_export_is_a_csv_of_the_filtered_clients_without_health_data(owner, tenant_a, base):
    base.alert = "Cukrzyca"
    base.birth_day, base.birth_month = 14, 3
    base.save()
    base.tags.add(ClientTag.objects.create(tenant=tenant_a, name="VIP"))
    ClientConsent.objects.create(
        tenant=tenant_a,
        client=base,
        channel="sms",
        purpose="notifications",
        granted=True,
        source="reception",
    )

    response = owner.get(reverse("client-export"), {"search": "lucja"})

    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert 'filename="klienci.csv"' in response["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
    assert rows[0][:7] == [
        "Imię",
        "Nazwisko",
        "Telefon",
        "Adres e-mail",
        "Tagi",
        "Urodziny",
        "Miejscowość",
    ]
    assert rows[1] == [
        "Łucja",
        "Żak",
        # The apostrophe keeps Excel from reading the number as a formula.
        "'+48601234567",
        "",
        "VIP",
        "14.03",
        "",
        "tak",
        "nie",
        "nie",
        "nie",
        "nie",
    ]
    assert len(rows) == 2
    assert "Cukrzyca" not in response.content.decode("utf-8-sig")


# --- Tags --------------------------------------------------------------------------------------


def test_tags_have_unique_names_and_a_colour(staff, tenant_a):
    response = staff.post(reverse(TAGS), {"name": "VIP", "color": "#ffd8a8"}, format="json")

    assert response.status_code == 201
    assert response.json()["color"] == "#FFD8A8"
    assert staff.post(reverse(TAGS), {"name": "vip"}, format="json").json().keys() == {"name"}
    assert staff.post(reverse(TAGS), {"name": "Laser"}, format="json").json()["color"] == "#E9ECEF"
