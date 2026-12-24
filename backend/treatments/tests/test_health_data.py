"""Health data on the client card (TRT-8): the lists, the log of openings, the copy for the client
and the withdrawn consent."""

import datetime as dt
import io

import pytest
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from clients.merge import merge_clients
from clients.models import Client
from core.models import Membership, Perm, Role
from treatments.models import AccessKind, SensitiveAccess, SignedForm

from .conftest import CURRENT, hand_over
from .test_records import ENERGY, VISIT, record_url
from .test_signed_forms import form_url, hand_over_again, sign, submission

pytestmark = pytest.mark.django_db


def card(client, name=""):
    return reverse(f"client-treatments{name}", kwargs={"pk": client.pk})


def consent_url(client):
    return reverse("client-health-consent", kwargs={"pk": client.pk})


def withdraw(api, client, day=None):
    day = day or timezone.localdate()
    return api.post(consent_url(client), {"withdrawn_on": day}, format="json")


def opened():
    return list(SensitiveAccess.objects.order_by("pk").values_list("kind", flat=True))


@pytest.fixture
def device(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def signed(device, visit):
    hand_over(device, visit)
    response = sign(device)
    assert response.status_code == 200, response.json()
    return SignedForm.objects.get()


@pytest.fixture
def record(owner, add_template, price_list, add_visit):
    add_template(
        kind="record", name="Zapis", blocks=[ENERGY], services=[price_list.legs.pk], published=True
    )
    data = {"item": add_visit(40).items.get().pk, "values": {"energy": "18.5"}, "notes": "Rumień"}
    response = owner.post(reverse("treatment-record-list"), data, format="json")
    assert response.status_code == 201, response.json()
    return response.json()


class TestTheClientCard:
    def test_lists_forms_and_records_without_what_is_in_them(self, owner, natalia, signed, record):
        response = owner.get(card(natalia))

        found = response.json()
        assert [(row["id"], row["name"]) for row in found["forms"]] == [
            (signed.pk, "Epilacja laserowa")
        ]
        assert [(row["id"], row["service"]) for row in found["records"]] == [
            (record["id"], "Laser łydki")
        ]
        assert "Rumień" not in response.content.decode()
        assert "answers" not in response.content.decode()
        assert opened() == []

    @pytest.mark.parametrize("role", [Role.RECEPTION, Role.STAFF])
    def test_needs_the_flag(self, api_client_for, tenant_a, natalia, signed, role):
        assert api_client_for(tenant_a, role=role).get(card(natalia)).status_code == 403

    def test_a_person_with_own_visits_sees_only_their_clients(
        self, api_client_for, tenant_a, natalia, basia, signed, record
    ):
        client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.TREATMENT_RECORDS])
        assert client.get(card(natalia)).status_code == 404
        assert client.get(record_url(record["id"])).status_code == 404

        basia.membership = Membership.objects.get(user=client.user)
        basia.save()

        assert client.get(card(natalia)).status_code == 200
        assert client.get(record_url(record["id"])).json()["notes"] == "Rumień"

    def test_another_business_gets_nothing(self, api_client_for, tenant_b, natalia, signed):
        other = api_client_for(tenant_b)

        for url in (card(natalia), card(natalia, "-log"), consent_url(natalia)):
            assert other.get(url).status_code == 404
        assert withdraw(other, natalia).status_code == 404
        assert not SensitiveAccess.objects.exists()


class TestTheLog:
    def test_says_who_opened_what(self, owner, natalia, visit, signed, record):
        owner.get(form_url(signed))
        owner.get(record_url(record["id"]))
        owner.get(VISIT, {"booking": visit.pk})

        rows = owner.get(card(natalia, "-log")).json()

        name = owner.user.get_full_name() or owner.user.email
        assert [(row["kind"], row["name"], row["person"]) for row in rows] == [
            ("visit_records", "", name),
            ("record", "Laser łydki", name),
            ("form", "Epilacja laserowa", name),
        ]
        assert all(row["day"] and row["opened_at"] for row in rows)

    @pytest.mark.parametrize("name", ["detail", "history"])
    def test_the_history_counts_too(self, owner, signed, record, name):
        assert owner.get(form_url(signed, name)).status_code == 200
        assert owner.get(record_url(record["id"], name)).status_code == 200

        assert opened() == ["form", "record"]

    def test_the_pdf_has_its_own_kind(self, owner, signed):
        assert owner.get(form_url(signed, "pdf")).status_code == 200

        assert opened() == ["pdf"]

    def test_reading_an_open_page_again_is_one_opening(self, owner, signed):
        owner.get(form_url(signed))
        owner.get(form_url(signed))
        assert opened() == ["form"]

        SensitiveAccess.objects.update(created_at=timezone.now() - dt.timedelta(minutes=11))
        owner.get(form_url(signed))

        assert opened() == ["form", "form"]

    def test_each_person_has_an_own_entry(self, owner, api_client_for, tenant_a, signed):
        owner.get(form_url(signed))
        api_client_for(tenant_a, role=Role.MANAGER).get(form_url(signed))

        assert SensitiveAccess.objects.values("user").distinct().count() == 2

    def test_a_refused_opening_and_an_empty_page_are_not_logged(
        self, owner, api_client_for, tenant_a, visit, signed
    ):
        api_client_for(tenant_a, role=Role.RECEPTION).get(form_url(signed))
        owner.get(VISIT, {"booking": visit.pk})

        assert opened() == []

    @pytest.mark.parametrize("role", [Role.MANAGER, Role.RECEPTION, Role.STAFF])
    def test_is_for_the_owner(self, api_client_for, tenant_a, natalia, role):
        assert api_client_for(tenant_a, role=role).get(card(natalia, "-log")).status_code == 403

    def test_moves_with_a_merge(self, owner, tenant_a, natalia, signed, record):
        owner.get(form_url(signed))
        kept = Client.objects.create(tenant=tenant_a, first_name="Natalia", last_name="Sowa")

        merge_clients(kept, natalia, {})

        assert len(owner.get(card(kept, "-log")).json()) == 1
        found = owner.get(card(kept)).json()
        assert (len(found["forms"]), len(found["records"])) == (1, 1)


class TestTheCopyForTheClient:
    def url(self, client):
        return reverse("client-data-copy", kwargs={"pk": client.pk})

    def test_has_the_forms_and_the_records(self, owner, natalia, signed, record):
        response = owner.get(self.url(natalia))

        book = load_workbook(io.BytesIO(response.content))
        text = {
            name: "\n".join(
                " | ".join(str(value or "") for value in row)
                for row in book[name].iter_rows(values_only=True)
            )
            for name in ("Karty", "Zapisy zabiegów")
        }
        assert "Czy jest Pani w ciąży? | nie" in text["Karty"]
        assert "Zgadzam się na zabieg: Laser łydki. | tak" in text["Karty"]
        assert "Energia: 18,5 J/cm²" in text["Zapisy zabiegów"]
        assert "Rumień" in text["Zapisy zabiegów"]
        assert opened() == [AccessKind.COPY]

    def test_health_data_needs_its_own_flag(self, api_client_for, tenant_a, natalia, visit, device):
        client = api_client_for(
            tenant_a, role=Role.RECEPTION, permissions=[Perm.MANAGE_CLIENTS, Perm.EXPORT_DATA]
        )
        assert client.get(self.url(natalia)).status_code == 200
        hand_over(device, visit)
        sign(device)

        assert client.get(self.url(natalia)).status_code == 403


class TestTheWithdrawnConsent:
    def test_is_recorded_with_the_day_and_the_person(self, owner, natalia, signed):
        assert owner.get(consent_url(natalia)).json() == {
            "signed_on": timezone.localdate().isoformat(),
            "withdrawn_on": None,
            "recorded_by": None,
        }

        response = withdraw(owner, natalia)

        assert response.status_code == 200
        assert response.json()["withdrawn_on"] == timezone.localdate().isoformat()
        assert response.json()["recorded_by"] == (owner.user.get_full_name() or owner.user.email)
        assert withdraw(owner, natalia).status_code == 400

    def test_old_answers_are_not_used_again_and_a_new_form_is_a_new_consent(
        self, owner, device, natalia, visit, signed, add_visit
    ):
        withdraw(owner, natalia)
        hand_over_again(device, add_visit(0, hour=12))

        assert device.get(CURRENT).json()["content"]["forms"][0]["previous"] is None
        assert sign(device, submission()).status_code == 200

        assert owner.get(consent_url(natalia)).json()["withdrawn_on"] is None

    def test_the_day_must_make_sense(self, owner, natalia, visit, device):
        assert withdraw(owner, natalia).status_code == 400
        hand_over(device, visit)
        sign(device)

        today = timezone.localdate()
        assert withdraw(owner, natalia, today + dt.timedelta(days=1)).status_code == 400
        assert withdraw(owner, natalia, today - dt.timedelta(days=1)).status_code == 400

    def test_who_may_record_it(self, api_client_for, tenant_a, natalia, signed):
        assert withdraw(api_client_for(tenant_a, role=Role.STAFF), natalia).status_code == 403
        assert withdraw(api_client_for(tenant_a, role=Role.RECEPTION), natalia).status_code == 200
