"""Signing (TRT-3): the checks, the frozen copy, clients under 18, the previous form, and what the
salon does afterwards."""

import base64
import datetime as dt
import io
from contextlib import contextmanager
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone
from PIL import Image, ImageDraw
from pypdf import PdfReader

from bookings.models import BookingStatus
from clients.merge import merge_clients
from clients.models import Client
from core.models import Membership, Perm, Role
from staff.models import StaffMember
from treatments.models import SignedForm, SigningSession, SigningStatus
from treatments.signed_forms import is_intact, is_minor

from .conftest import (
    CONSENT,
    CURRENT,
    GUARDIAN_HEALTH,
    HEALTH,
    QUESTION,
    forms_url,
    hand_over,
    template_url,
)

pytestmark = pytest.mark.django_db

SIGN = reverse("signing-sign")
NO_GUARDIAN = reverse("signing-no-guardian")


def drawing(*line, size=(300, 100)):
    """A signature as the browser sends it: dark ink on a transparent background."""
    image = Image.new("RGBA", size)
    if line:
        ImageDraw.Draw(image).line(line, fill=(20, 20, 60, 255), width=3)
    file = io.BytesIO()
    image.save(file, "PNG")
    return file.getvalue()


PNG = drawing(10, 80, 150, 20, 290, 70)
GUARDIAN_PNG = drawing(10, 20, 290, 80)
SKIN = {
    "type": "question",
    "id": "healthy_skin",
    "text": "Czy skóra jest zdrowa?",
    "flag": "no",
}
MEDICINES = {
    "type": "question",
    "id": "medicines",
    "text": "Czy bierze Pani leki?",
    "details": "Jakie?",
    "flag": "yes",
}
COFFEE = {"type": "question", "id": "coffee", "text": "Czy pije Pani kawę?", "flag": None}


@contextmanager
def unfrozen():
    """Without the trigger that refuses changes, to put a form in the past or to tamper with it."""
    table = "ALTER TABLE treatments_signedform {} TRIGGER treatments_signed_form_frozen"
    with connection.cursor() as cursor:
        # PostgreSQL refuses ALTER TABLE while foreign key checks wait for the commit.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute(table.format("DISABLE"))
        yield
        cursor.execute(table.format("ENABLE"))


def picture(data=PNG):
    return "data:image/png;base64," + base64.b64encode(data).decode()


def answer(question, value="no", details=""):
    return {"question": question, "answer": value, "details": details}


def submission(**fields):
    return {
        "adult": True,
        "answers": [answer("pregnancy")],
        "ticked": ["health_data", "treatment_consent"],
        "signature": picture(),
    } | fields


GUARDIAN = {
    "name": "Maria Sowa",
    "role": "parent",
    "ticked": ["guardian_health_data"],
    "signature": picture(GUARDIAN_PNG),
}
# The consent to store health information is the parent's.
MINOR = submission(adult=False, ticked=["treatment_consent"], guardian=GUARDIAN)


def sign(client, data=None):
    return client.post(SIGN, data or submission(), format="json")


def born(client, day):
    client.birth_year, client.birth_month, client.birth_day = day.year, day.month, day.day
    client.save()


def form_url(form, name="detail"):
    pk = form.pk if isinstance(form, SignedForm) else form
    return reverse(f"signed-form-{name}", kwargs={"pk": pk})


def years_ago(years, days=0):
    today = timezone.localdate()
    return today.replace(year=today.year - years, day=min(today.day, 28)) + dt.timedelta(days=days)


@pytest.fixture
def device(api_client_for, tenant_a):
    """Another login of the salon, so ``owner`` stays unlocked."""
    return api_client_for(tenant_a)


@pytest.fixture
def signed(device, visit):
    hand_over(device, visit)
    response = sign(device)
    assert response.status_code == 200, response.json()
    return SignedForm.objects.get()


class TestWhatTheClientReads:
    def test_the_texts_are_filled_in(self, device, visit, laser, natalia, tenant_a):
        hand_over(device, visit)

        content = device.get(CURRENT).json()["content"]

        assert content["first_name"] == "Natalia"
        assert content["salon"] == tenant_a.name
        assert content["minor"] is None
        assert content["treatments"] == ["Laser łydki"]
        assert [block["id"] for block in content["common"]] == [
            "health_data",
            "guardian_health_data",
        ]
        (form,) = content["forms"]
        assert form["name"] == "Epilacja laserowa"
        assert form["blocks"][1]["text"] == "Zgadzam się na zabieg: Laser łydki."
        assert form["previous"] is None

    def test_nothing_is_shown_after_the_form_ends(self, device, visit):
        hand_over(device, visit)
        sign(device)

        current = device.get(CURRENT).json()

        assert (current["state"], current["content"]) == ("signed", None)

    def test_nothing_about_the_card_reaches_the_device(self, device, visit, natalia):
        natalia.phone, natalia.last_name, natalia.alert = "+48601234567", "Tajna", "Uwaga"
        natalia.save()
        hand_over(device, visit)

        text = device.get(CURRENT).content.decode()

        assert not [word for word in ("601234567", "Tajna", "Uwaga") if word in text]


class TestChecks:
    @pytest.fixture(autouse=True)
    def open_form(self, device, visit):
        hand_over(device, visit)

    @pytest.mark.parametrize(
        ("changes", "problems"),
        [
            (
                {"ticked": ["treatment_consent"]},
                {"ticked": {"health_data": ["Zaznacz to oświadczenie."]}},
            ),
            ({"answers": []}, {"answers": {"pregnancy": ["Odpowiedz na to pytanie."]}}),
            ({"signature": ""}, {"signature": ["Podpisz się w polu."]}),
            (
                {"signature": "data:image/png;base64,PHN2Zz4="},
                {"signature": ["Podpisz się w polu."]},
            ),
            # An empty field, a broken picture and one that unpacks to a huge size.
            ({"signature": picture(drawing())}, {"signature": ["Podpisz się w polu."]}),
            ({"signature": picture(PNG[:60])}, {"signature": ["Podpisz się w polu."]}),
            (
                {"signature": picture(drawing(0, 0, 9, 9, size=(4000, 2001)))},
                {"signature": ["Podpisz się w polu."]},
            ),
            (
                {"signature": picture(PNG + b"x" * 300 * 1024)},
                {"signature": ["Podpis jest za duży. Wyczyść go i podpisz jeszcze raz."]},
            ),
            ({"adult": None}, {"adult": ["Zaznacz, czy masz ukończone 18 lat."]}),
        ],
    )
    def test_an_incomplete_form_is_refused_and_not_saved(self, device, changes, problems):
        response = sign(device, submission(**changes))

        assert response.status_code == 400
        assert response.json() == problems
        assert not SignedForm.objects.exists()
        assert SigningSession.objects.get().status == SigningStatus.WAITING

    def test_a_second_signature_is_refused(self, device):
        assert sign(device).status_code == 200

        response = sign(device)

        assert response.status_code == 409
        assert response.json()["state"] == "signed"
        assert SignedForm.objects.count() == 1

    def test_an_expired_form_is_refused(self, device):
        SigningSession.objects.update(expires_at=timezone.now())

        response = sign(device)

        assert (response.status_code, response.json()["state"]) == (409, "expired")
        assert not SignedForm.objects.exists()

    def test_a_visit_cancelled_meanwhile(self, device, visit):
        visit.status = BookingStatus.CANCELLED_CLIENT
        visit.save()

        assert sign(device).status_code == 409


class TestWhatIsSaved:
    def test_the_copy_keeps_its_words(self, owner, signed, laser, natalia, price_list, device):
        owner.patch(
            template_url(laser["id"]),
            {"name": "Inna nazwa", "blocks": [CONSENT | {"text": "Inny tekst."}]},
            format="json",
        )
        owner.post(template_url(laser["id"], "publish"))
        price_list.legs.name = "Inny zabieg"
        price_list.legs.save()
        signed.refresh_from_db()

        assert signed.content["form"] == {"name": "Epilacja laserowa", "version": 1}
        assert signed.content["treatments"] == ["Laser łydki"]
        assert signed.content["client"] == {
            "name": "Natalia Sowa",
            "birth_date": None,
            "said_adult": True,
        }
        assert signed.content["blocks"][1]["text"] == "Zgadzam się na zabieg: Laser łydki."
        assert signed.content["answers"] == {"pregnancy": {"answer": "no", "details": ""}}
        assert signed.content["ticked"] == ["health_data", "treatment_consent"]
        assert signed.signature.read() == PNG
        assert signed.handed_over_by == device.user
        assert is_intact(signed)

    def test_two_templates_ask_the_same_question_once(
        self, device, add_template, add_visit, laser, price_list
    ):
        add_template(
            name="Henna",
            services=[price_list.henna.pk],
            blocks=[QUESTION | {"flag": None}, MEDICINES, CONSENT | {"id": "henna_consent"}],
            published=True,
        )
        visit = add_visit(0, price_list.legs, price_list.henna)
        hand_over(device, visit)

        response = sign(
            device,
            submission(
                answers=[answer("pregnancy", "yes"), answer("medicines", "yes", " Izotek ")],
                ticked=["health_data", "treatment_consent", "henna_consent"],
            ),
        )

        assert response.status_code == 200, response.json()
        first, second = SignedForm.objects.order_by("content__form__name")
        assert first.content["answers"] == {"pregnancy": {"answer": "yes", "details": ""}}
        assert second.content["answers"]["pregnancy"]["answer"] == "yes"
        assert second.content["answers"]["medicines"] == {"answer": "yes", "details": "Izotek"}
        # Each form has its own flags for the same answer.
        assert (first.flags, second.flags) == (["pregnancy"], ["medicines"])
        assert second.content["ticked"] == ["health_data", "henna_consent"]

    def test_flags_are_worked_out_on_the_server(self, owner, device, laser, add_visit, price_list):
        owner.patch(
            template_url(laser["id"]),
            {"blocks": [QUESTION, SKIN, MEDICINES, COFFEE, CONSENT]},
            format="json",
        )
        owner.post(template_url(laser["id"], "publish"))
        hand_over(device, add_visit(0))
        sign(
            device,
            submission(
                answers=[
                    answer("pregnancy", "no"),
                    answer("healthy_skin", "no"),
                    answer("medicines", "unknown"),
                    answer("coffee", "unknown"),
                ]
            ),
        )

        assert SignedForm.objects.get().flags == ["healthy_skin", "medicines"]

    def test_the_database_refuses_changes(self, signed):
        changes: list[dict[str, Any]] = [
            {"content": {}},
            {"flags": ["x"]},
            {"signed_on": dt.date(2020, 1, 1)},
            {"signature": "other.png"},
            {"content_hash": "0" * 64},
            {"previous": signed},
        ]
        for change in changes:
            with pytest.raises(IntegrityError, match="cannot be changed"), transaction.atomic():
                SignedForm.objects.filter(pk=signed.pk).update(**change)
        signed.refresh_from_db()
        assert is_intact(signed)

    def test_a_changed_copy_no_longer_matches_its_checksum(self, signed):
        signed.content["answers"]["pregnancy"]["answer"] = "yes"
        with unfrozen():
            signed.save()

        assert not is_intact(signed)


class TestUnder18:
    @pytest.mark.parametrize(
        ("birthday", "day", "minor"),
        [
            (dt.date(2009, 3, 10), dt.date(2027, 3, 9), True),
            (dt.date(2009, 3, 10), dt.date(2027, 3, 10), False),
            (dt.date(2008, 2, 29), dt.date(2026, 2, 27), True),
            (dt.date(2008, 2, 29), dt.date(2026, 2, 28), False),
        ],
    )
    def test_of_age_on_the_18th_birthday(self, natalia, birthday, day, minor):
        born(natalia, birthday)

        assert is_minor(natalia, day) is minor

    def test_a_birthday_without_a_year_does_not_tell_the_age(self, natalia):
        natalia.birth_day, natalia.birth_month = 10, 3

        assert is_minor(natalia, dt.date(2027, 3, 10)) is None

    def test_the_birth_date_decides_not_the_answer(self, device, visit, natalia):
        born(natalia, years_ago(16))
        hand_over(device, visit)
        assert device.get(CURRENT).json()["content"]["minor"] is True

        response = sign(device, submission(adult=True))

        assert response.status_code == 400
        assert set(response.json()["guardian"]) == {"name", "role", "ticked", "signature"}

    def test_a_parent_signs_too(self, device, visit, natalia):
        hand_over(device, visit)

        assert sign(device, MINOR).status_code == 200, "without a birth date, from the answer"

        form = SignedForm.objects.get()
        assert form.is_minor
        assert (form.guardian_name, form.guardian_role) == ("Maria Sowa", "parent")
        assert form.guardian_signature.read() == GUARDIAN_PNG
        assert form.content["ticked"] == ["guardian_health_data", "treatment_consent"]
        assert form.content["client"]["said_adult"] is False
        assert is_intact(form)
        natalia.refresh_from_db()
        assert natalia.birth_year is None

    @pytest.mark.parametrize(
        ("changes", "field"),
        [
            ({"name": " "}, "name"),
            ({"role": ""}, "role"),
            ({"ticked": []}, "ticked"),
            ({"signature": ""}, "signature"),
        ],
    )
    def test_the_parents_part_has_to_be_complete(self, device, visit, changes, field):
        hand_over(device, visit)

        response = sign(device, MINOR | {"guardian": GUARDIAN | changes})

        assert response.status_code == 400
        assert list(response.json()) == ["guardian"]
        assert list(response.json()["guardian"]) == [field]

    def test_also_with_the_previous_form(self, device, add_visit, laser, natalia):
        born(natalia, years_ago(16))
        hand_over(device, add_visit(0, hour=6))
        assert sign(device, MINOR).status_code == 200
        hand_over_again(device, add_visit(0))

        assert sign(device, submission(use_previous=True)).status_code == 400
        assert sign(device, MINOR | {"use_previous": True}).status_code == 200

    def test_an_adult_needs_no_parent(self, device, visit, natalia):
        born(natalia, years_ago(18))
        hand_over(device, visit)

        assert sign(device, submission(adult=None)).status_code == 200
        form = SignedForm.objects.get()
        assert not form.is_minor
        assert form.content["client"]["said_adult"] is None

    def test_without_a_parent_nothing_is_saved(self, owner, device, visit):
        hand_over(device, visit)

        assert device.post(NO_GUARDIAN).json()["state"] == "no_guardian"

        assert not SignedForm.objects.exists()
        assert owner.get(forms_url(visit)).json()["state"] == "needs_guardian"
        assert device.post(NO_GUARDIAN).status_code == 409
        assert sign(device).status_code == 409


def hand_over_again(client, booking):
    """The login is still locked to the first form, so the lock goes first."""
    session = client.session
    session.pop("signing_session", None)
    session.save()
    assert hand_over(client, booking).status_code == 200


class TestThePreviousForm:
    @pytest.fixture
    def earlier(self, device, add_visit, laser):
        """A form signed ``days`` ago."""

        def make(days):
            visit = add_visit(0, hour=6)
            hand_over(device, visit)
            sign(device, submission(answers=[answer("pregnancy", "unknown")]))
            form = SignedForm.objects.get(booking=visit)
            day = timezone.localdate() - dt.timedelta(days=days)
            with unfrozen():
                SignedForm.objects.filter(pk=form.pk).update(signed_on=day)
            form.refresh_from_db()
            return form

        return make

    def offered(self, device, visit):
        hand_over_again(device, visit)
        return device.get(CURRENT).json()["content"]["forms"][0]["previous"]

    def test_is_offered_with_its_answers_and_linked(self, device, add_visit, earlier):
        form = earlier(40)

        assert self.offered(device, add_visit(0)) == {
            "signed_on": form.signed_on.isoformat(),
            "answers": [answer("pregnancy", "unknown")],
        }
        sign(device, submission(use_previous=True))
        assert SignedForm.objects.latest("pk").previous == form

    def test_filling_in_from_the_beginning_does_not_link(self, device, add_visit, earlier):
        earlier(40)
        hand_over_again(device, add_visit(0))
        sign(device)

        assert SignedForm.objects.latest("pk").previous is None

    def test_not_after_12_months(self, device, add_visit, earlier):
        earlier(370)

        assert self.offered(device, add_visit(0)) is None

    def test_not_after_a_new_version(self, owner, device, add_visit, earlier, laser):
        earlier(40)
        owner.patch(template_url(laser["id"]), {"blocks": [SKIN, CONSENT]}, format="json")
        owner.post(template_url(laser["id"], "publish"))

        assert self.offered(device, add_visit(0)) is None

    def test_not_a_voided_one(self, owner, device, add_visit, earlier):
        form = earlier(40)
        owner.post(form_url(form, "void"), {"reason": "Pomyłka"})

        assert self.offered(device, add_visit(0)) is None


class TestTheStateOfTheVisit:
    def state(self, owner, visit):
        return owner.get(forms_url(visit)).json()["state"]

    def test_from_missing_to_signed(self, owner, device, visit):
        assert self.state(owner, visit) == "missing"
        hand_over(device, visit)
        assert self.state(owner, visit) == "waiting"
        sign(device)
        assert self.state(owner, visit) == "signed"

        response = hand_over(owner, visit)
        assert response.json()["detail"] == "Karty z tej wizyty są już podpisane."

    def test_a_flag_has_to_be_checked(self, owner, device, visit):
        hand_over(device, visit)
        sign(device, submission(answers=[answer("pregnancy", "yes")]))
        row = owner.get(forms_url(visit)).json()
        assert (row["state"], row["signed"][0]["needs_check"]) == ("to_check", True)

        url = form_url(row["signed"][0]["id"], "decision")
        refused = owner.post(url, {"decision": "not_done"})
        assert refused.json() == {"note": ["Napisz, dlaczego nie wykonujemy zabiegu."]}
        decided = owner.post(url, {"decision": "done", "note": "Po rozmowie."}).json()

        assert (decided["decision"], decided["decision_note"]) == ("done", "Po rozmowie.")
        assert decided["decided_by"]
        assert self.state(owner, visit) == "signed"

    def test_a_voided_form_does_not_count(self, owner, visit, signed):
        response = owner.post(form_url(signed, "void"), {"reason": "Zły zabieg"})

        assert response.json()["void_reason"] == "Zły zabieg"
        assert self.state(owner, visit) == "missing"
        assert owner.get(form_url(signed)).status_code == 200
        assert owner.post(form_url(signed, "void"), {"reason": "x"}).status_code == 400
        assert owner.post(form_url(signed, "decision"), {"decision": "done"}).status_code == 400

    def test_a_form_counts_only_for_its_day(self, owner, visit, signed):
        for item in visit.items.all():
            item.starts_at += dt.timedelta(days=1)
            item.ends_at += dt.timedelta(days=1)
            item.save()

        assert self.state(owner, visit) == "missing"

    def test_a_visit_without_forms_has_no_state(self, owner, laser, add_visit, price_list):
        assert self.state(owner, add_visit(0, price_list.henna)) is None

    def test_the_answers_are_not_in_the_state(self, api_client_for, tenant_a, visit, signed):
        reception = api_client_for(tenant_a, role=Role.RECEPTION)

        row = reception.get(forms_url(visit)).json()["signed"][0]

        assert set(row) == {"id", "name", "signed_at", "needs_check", "decision", "sealed_until"}


class TestWhoReadsTheAnswers:
    @pytest.mark.parametrize("role", [Role.RECEPTION, Role.STAFF])
    def test_not_without_the_flag(self, api_client_for, tenant_a, signed, role):
        client = api_client_for(tenant_a, role=role)

        assert client.get(form_url(signed)).status_code == 403
        assert client.get(form_url(signed, "history")).status_code == 403
        assert client.post(form_url(signed, "void"), {"reason": "x"}).status_code == 403
        assert client.post(form_url(signed, "decision"), {"decision": "done"}).status_code == 403

    def test_earlier_forms_of_an_own_client_are_only_for_reading(
        self, api_client_for, tenant_a, signed, add_visit
    ):
        dorota = StaffMember.objects.create(tenant=tenant_a, first_name="Dorota")
        client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.TREATMENT_RECORDS])
        dorota.membership = Membership.objects.get(user=client.user)
        dorota.save()
        assert client.get(form_url(signed)).status_code == 404

        add_visit(0, person=dorota)

        assert client.get(form_url(signed)).status_code == 200
        assert client.post(form_url(signed, "decision"), {"decision": "done"}).status_code == 404
        assert client.post(form_url(signed, "void"), {"reason": "x"}).status_code == 404


class TestTheClientOfAForm:
    def test_stays_on_the_visit(self, owner, tenant_a, visit, signed):
        zofia = Client.objects.create(tenant=tenant_a, first_name="Zofia")

        response = owner.patch(
            reverse("booking-detail", kwargs={"pk": visit.pk}),
            {"version": visit.version, "client": zofia.pk},
            format="json",
        )

        assert response.status_code == 400

    def test_a_merge_moves_the_forms(self, tenant_a, natalia, signed):
        kept = Client.objects.create(tenant=tenant_a, first_name="Natalia", last_name="Sowa")

        merge_clients(kept, natalia, {})

        signed.refresh_from_db()
        assert signed.client == kept
        assert is_intact(signed)


def test_the_common_part_is_checked_with_the_forms(
    owner, add_template, price_list, device, add_visit
):
    """A statement added to the common part is required of the person it belongs to."""
    truthful = HEALTH | {"id": "truthful", "text": "Odpowiedzi są prawdziwe."}
    add_template(
        kind="common", name="W", blocks=[HEALTH, truthful, GUARDIAN_HEALTH], published=True
    )
    add_template(services=[price_list.legs.pk], published=True)
    hand_over(device, add_visit(0))

    assert list(sign(device).json()["ticked"]) == ["truthful"]
    # A minor still says that her answers are true.
    assert list(sign(device, MINOR).json()["ticked"]) == ["truthful"]


class TestThePdf:
    def text(self, client, form):
        response = client.get(form_url(form, "pdf"))
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert response["Cache-Control"] == "private, no-store"
        reader = PdfReader(io.BytesIO(response.getvalue()))
        text = " ".join(" ".join(page.extract_text() for page in reader.pages).split())
        return text, reader

    def test_has_what_the_client_signed_with_polish_letters(self, owner, device, signed):
        text, reader = self.text(owner, signed)

        for words in (
            "Epilacja laserowa",
            "Klientka: Natalia Sowa",
            "Zabieg: Laser łydki",
            "18 lat lub więcej, według klientki: Tak",
            "Czy jest Pani w ciąży?",
            "Nie",
            "Zgadzam się na zabieg: Laser łydki.",
            "Zgadzam się na zapisanie informacji o zdrowiu.",
            "Podpis klientki: Natalia Sowa",
            signed.content_hash,
        ):
            assert words in text
        assert "Rodzic" not in text
        assert sum(len(page.images) for page in reader.pages) == 1

    def test_of_a_client_under_18_has_the_parents_part(self, owner, device, visit):
        hand_over(device, visit)
        sign(device, MINOR)

        text, reader = self.text(owner, SignedForm.objects.get())

        assert "Rodzic: Maria Sowa" in text
        assert "Rodzic lub opiekun: Zgadzam się" in text
        assert sum(len(page.images) for page in reader.pages) == 2

    def test_all_letters_and_long_answers(self, owner, device, laser, add_visit):
        letters = "ąćęłńóśźż ĄĆĘŁŃÓŚŹŻ „cytat” Наталія 🙂"
        blocks = [
            {"type": "text", "id": "about", "title": "Zażółć", "text": letters + " słowo" * 400},
            QUESTION | {"details": "Jakie?"},
            {"type": "advice", "id": "after", "when": "after", "items": ["Bez słońca"] * 10},
            CONSENT,
        ]
        owner.patch(template_url(laser["id"]), {"blocks": blocks}, format="json")
        owner.post(template_url(laser["id"], "publish"))
        hand_over(device, add_visit(0))
        details = "Gęślą jaźń " * 40
        sign(device, submission(answers=[answer("pregnancy", "yes", details)]))

        text, reader = self.text(owner, SignedForm.objects.get())

        assert len(reader.pages) > 1
        for words in ("ąćęłńóśźż ĄĆĘŁŃÓŚŹŻ „cytat” Наталія", "Tak: Gęślą jaźń", "Po zabiegu"):
            assert words in text

    def test_is_made_after_signing_and_only_once(
        self, owner, device, visit, django_capture_on_commit_callbacks
    ):
        hand_over(device, visit)
        with django_capture_on_commit_callbacks(execute=True):
            sign(device)
        form = SignedForm.objects.get()
        assert form.pdf.name
        assert ".pdf" in form.pdf.name

        self.text(owner, form)

        form.refresh_from_db()
        assert SignedForm.objects.get().pdf.name == form.pdf.name
        assert form.history.count() == 1
        with pytest.raises(IntegrityError, match="cannot be changed"), transaction.atomic():
            SignedForm.objects.filter(pk=form.pk).update(pdf="other.pdf")

    def test_signing_works_without_the_queue(
        self, device, visit, monkeypatch, django_capture_on_commit_callbacks
    ):
        def broken(*args):
            raise ConnectionError

        monkeypatch.setattr("treatments.signed_forms.make_signed_form_pdf.delay", broken)
        hand_over(device, visit)

        with django_capture_on_commit_callbacks(execute=True):
            assert sign(device).status_code == 200

    @pytest.mark.parametrize("role", [Role.RECEPTION, Role.STAFF])
    def test_needs_the_flag(self, api_client_for, tenant_a, signed, role):
        client = api_client_for(tenant_a, role=role)

        assert client.get(form_url(signed, "pdf")).status_code == 403
