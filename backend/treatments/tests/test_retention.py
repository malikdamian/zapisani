"""How long health data is kept, its deletion, and the forms sealed after a removal (TRT-8)."""

import datetime as dt
import json
from pathlib import Path

import pytest
from dateutil.relativedelta import relativedelta
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingItem, BookingStatus
from clients.removal import removal_state, remove_client_data
from core.models import Perm, Role
from treatments.models import (
    HealthDataErasure,
    SensitiveAccess,
    SignedForm,
    TreatmentRecord,
    TreatmentSettings,
)

from .conftest import forms_url, hand_over
from .test_health_data import card, withdraw
from .test_records import ENERGY, VISIT
from .test_signed_forms import MINOR, born, form_url, hand_over_again, sign, unfrozen

pytestmark = pytest.mark.django_db

RETENTION = reverse("treatment-retention")


@pytest.fixture(autouse=True)
def files(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def device(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def keep(owner, device, add_template, price_list, add_visit, laser):
    """A form and a record from ``years`` ago. Returns the visit."""
    add_template(
        kind="record", name="Zapis", blocks=[ENERGY], services=[price_list.legs.pk], published=True
    )

    def make(years, days=0, data=None, **fields):
        visit = add_visit(0, status=BookingStatus.COMPLETED, **fields)
        hand_over_again(device, visit)
        response = sign(device, data)
        assert response.status_code == 200, response.json()
        sent = {"item": visit.items.get().pk, "values": {"energy": "16"}, "notes": "Rumień"}
        assert owner.post(reverse("treatment-record-list"), sent, format="json").status_code == 201
        back = relativedelta(years=years, days=days)
        with unfrozen():
            for form in SignedForm.objects.filter(booking=visit):
                SignedForm.objects.filter(pk=form.pk).update(
                    signed_on=form.signed_on - back, signed_at=form.signed_at - back
                )
        for item in visit.items.all():
            BookingItem.objects.filter(pk=item.pk).update(
                starts_at=item.starts_at - back, ends_at=item.ends_at - back
            )
        return visit

    return make


def stored(files):
    return [path for path in Path(files).rglob("*") if path.is_file()]


def due(api):
    response = api.get(RETENTION)
    assert response.status_code == 200, response.json()
    return [
        (row["client"], row["forms"], row["records"], row["birth_date_needed"])
        for row in response.json()["due"]
    ]


def erase(api, client):
    return api.post(RETENTION, {"client": client.pk}, format="json")


def remove(client, user, **options):
    remove_client_data(client, requested_on=timezone.localdate(), user=user, **options)


class TestWhatIsPastItsTime:
    def test_counts_from_the_last_visit(self, owner, natalia, keep, add_visit):
        keep(6)
        assert due(owner) == [(natalia.pk, 1, 1, False)]

        add_visit(30)

        assert due(owner) == []
        assert erase(owner, natalia).status_code == 400

    def test_one_day_earlier_nothing(self, owner, keep):
        keep(6, days=-1)

        assert due(owner) == []

    def test_a_planned_visit_counts_and_a_cancelled_one_does_not(
        self, owner, natalia, keep, add_visit
    ):
        keep(7)
        add_visit(10, status=BookingStatus.CANCELLED_CLIENT)
        assert len(due(owner)) == 1

        add_visit(-10, status=BookingStatus.SCHEDULED)

        assert due(owner) == []

    def test_the_salon_sets_the_time(self, owner, tenant_a, keep):
        keep(3)
        assert due(owner) == []

        TreatmentSettings.objects.update_or_create(tenant=tenant_a, defaults={"retention_years": 3})

        assert len(due(owner)) == 1

    def test_deleting_leaves_no_row_no_history_and_no_file(
        self, owner, natalia, keep, files, django_capture_on_commit_callbacks
    ):
        visit = keep(7)
        assert owner.get(form_url(SignedForm.objects.get(), "pdf")).status_code == 200
        assert any(path.suffix == ".pdf" for path in stored(files))
        form, record = SignedForm.objects.get().pk, TreatmentRecord.objects.get().pk
        assert stored(files)

        with django_capture_on_commit_callbacks(execute=True):
            response = erase(owner, natalia)

        assert response.json()["due"] == []
        assert not SignedForm.objects.exists() and not SignedForm.history.exists()
        assert not TreatmentRecord.objects.exists() and not TreatmentRecord.history.exists()
        assert stored(files) == []
        # The visit and the log of openings stay.
        visit.refresh_from_db()
        assert SensitiveAccess.objects.get().form is None
        assert len(owner.get(card(natalia, "-log")).json()) == 1
        erasure = HealthDataErasure.objects.get()
        assert (erasure.forms, erasure.records) == ([form], [record])
        assert erasure.erased_by == owner.user

    def test_a_later_form_loses_only_the_link_to_the_deleted_one(self, owner, natalia, keep):
        keep(8)
        old = SignedForm.objects.get()
        keep(7, hour=11)
        later = SignedForm.objects.exclude(pk=old.pk).get()
        with unfrozen():
            SignedForm.objects.filter(pk=later.pk).update(previous=old)
        born(natalia, timezone.localdate() - relativedelta(years=25, months=6))
        # 17 and a half at the first one: the 20th birthday has passed too.
        assert due(owner) == [(natalia.pk, 2, 2, False)]

        assert erase(owner, natalia).status_code == 200

        assert not SignedForm.objects.exists()

    @pytest.mark.parametrize("role", [Role.MANAGER, Role.RECEPTION, Role.STAFF])
    def test_only_the_owner_by_default(self, api_client_for, tenant_a, natalia, keep, role):
        keep(7)
        client = api_client_for(tenant_a, role=role)

        assert client.get(RETENTION).status_code == 403
        assert erase(client, natalia).status_code == 403

    def test_another_business_is_closed(self, api_client_for, tenant_b, natalia, keep):
        keep(7)
        other = api_client_for(tenant_b)

        assert due(other) == []
        assert erase(other, natalia).status_code == 400
        assert SignedForm.objects.exists()


class TestUnder18:
    def test_stays_until_the_20th_birthday(self, owner, natalia, keep):
        keep(7, data=MINOR)
        today = timezone.localdate()

        # 12 at the visit, 19 now.
        born(natalia, today - relativedelta(years=19))
        assert due(owner) == []
        assert erase(owner, natalia).status_code == 400

        born(natalia, today - relativedelta(years=20))
        assert due(owner) == [(natalia.pk, 1, 1, False)]

    def test_without_a_birth_date_the_list_asks_for_it(self, owner, natalia, keep):
        keep(7, data=MINOR)

        assert due(owner) == [(natalia.pk, 0, 0, True)]
        assert erase(owner, natalia).status_code == 400
        assert SignedForm.objects.exists()

    def test_the_question_waits_until_the_time_has_passed(self, owner, keep):
        keep(2, data=MINOR)

        assert due(owner) == []


class TestRemovingAClient:
    def test_deletes_records_and_seals_the_forms_inside_the_time(
        self, owner, api_client_for, tenant_a, natalia, keep
    ):
        visit = keep(1)
        form = SignedForm.objects.get()
        until = form.signed_on + relativedelta(years=6)
        state = removal_state(natalia)
        assert (state.sealed_forms, state.sealed_until) == (1, until)

        remove(natalia, owner.user)

        assert not TreatmentRecord.objects.exists() and not TreatmentRecord.history.exists()
        shown = owner.get(form_url(form)).json()
        assert shown["sealed_until"] == until.isoformat()
        assert shown["content"]["client"]["name"] == "Natalia Sowa"
        assert owner.get(card(natalia)).json()["forms"][0]["id"] == form.pk
        # Everyone else sees that there is a form, not what is in it.
        manager = api_client_for(tenant_a, role=Role.MANAGER)
        assert owner.get(form_url(form, "pdf")).status_code == 200
        assert manager.get(form_url(form)).status_code == 404
        assert manager.get(form_url(form, "pdf")).status_code == 404
        assert manager.get(form_url(form, "history")).status_code == 404
        assert manager.get(card(natalia)).json()["forms"] == []
        assert owner.get(forms_url(visit)).status_code == 200

    def test_a_sealed_form_cannot_be_voided_or_decided(self, owner, natalia, keep):
        keep(1)
        remove(natalia, owner.user)
        form = SignedForm.objects.get()

        assert owner.post(form_url(form, "void"), {"reason": "x"}).status_code == 404
        assert owner.post(form_url(form, "decision"), {"decision": "done"}).status_code == 404

    def test_no_new_record_and_no_new_form(self, owner, device, natalia, laser, add_visit):
        visit = add_visit(0, status=BookingStatus.COMPLETED)
        hand_over_again(device, visit)

        remove(natalia, owner.user)

        assert sign(device).status_code == 409
        assert owner.get(forms_url(visit)).json()["may_hand_over"] is False
        assert hand_over(owner, visit).status_code == 403
        sent = {"item": visit.items.get().pk, "values": {}, "notes": "Rumień"}
        response = owner.post(reverse("treatment-record-list"), sent, format="json")
        assert response.status_code == 400
        shown = owner.get(reverse("booking-detail", kwargs={"pk": visit.pk})).json()
        assert shown["client_info"]["data_removed_at"]
        assert not SignedForm.objects.exists() and not TreatmentRecord.objects.exists()

    def test_a_sealed_form_is_deleted_when_its_time_ends(self, owner, natalia, keep):
        keep(1)
        remove(natalia, owner.user)
        assert due(owner) == []

        SignedForm.objects.update(sealed_until=timezone.localdate())

        row = owner.get(RETENTION).json()["due"][0]
        assert (row["name"], row["data_removed"], row["forms"]) == ("Klientka usunięta", True, 1)
        assert erase(owner, natalia).status_code == 200
        assert not SignedForm.objects.exists()

    def test_forms_past_the_time_are_deleted_at_once(
        self, owner, natalia, keep, files, django_capture_on_commit_callbacks
    ):
        keep(7)

        with django_capture_on_commit_callbacks(execute=True):
            remove(natalia, owner.user)

        assert not SignedForm.objects.exists() and not SignedForm.history.exists()
        assert stored(files) == []

    def test_a_minor_without_a_birth_date_stops_it(self, owner, natalia, keep):
        keep(1, data=MINOR)
        form = SignedForm.objects.get()

        response = owner.post(
            reverse("client-data-removal", kwargs={"pk": natalia.pk}),
            {"typed_name": "Sowa", "requested_on": timezone.localdate()},
            format="json",
        )

        assert response.status_code == 400
        assert removal_state(natalia).birth_date_needed

        day = form.signed_on - relativedelta(years=10)
        born(natalia, day)
        remove(natalia, owner.user)

        form.refresh_from_db()
        assert form.sealed_until == day + relativedelta(years=20)

    def test_the_form_links_to_no_deleted_one(self, owner, natalia, keep):
        """``previous`` of a form that stays, when only the earlier one is past its time."""
        keep(1)
        old = SignedForm.objects.get()
        keep(0, hour=11)
        later = SignedForm.objects.exclude(pk=old.pk).get()
        with unfrozen():
            SignedForm.objects.filter(pk=later.pk).update(previous=old)
        SignedForm.objects.filter(pk=old.pk).update(sealed_until=timezone.localdate())

        remove(natalia, owner.user)

        assert not SignedForm.objects.filter(pk=old.pk).exists()
        later.refresh_from_db()
        assert later.previous is None and later.sealed_at


class TestAfterARestoredBackup:
    def test_the_same_forms_and_records_are_deleted_again(
        self, owner, natalia, keep, tmp_path, capsys
    ):
        keep(7)
        form, record = SignedForm.objects.get(), TreatmentRecord.objects.get()
        erased_at = timezone.now() - dt.timedelta(days=2)
        # The log of the lost database; this one still has the rows.
        HealthDataErasure.objects.create(
            tenant=natalia.tenant, client=natalia, forms=[form.pk], records=[record.pk],
            erased_at=erased_at,
        )  # fmt: skip
        call_command("client_removals", "export")
        lines = capsys.readouterr().out
        assert [set(json.loads(line)) for line in lines.splitlines()] == [
            {"tenant", "client", "forms", "records", "erased_at"}
        ]
        HealthDataErasure.objects.all().delete()
        path = tmp_path / "removals.jsonl"
        path.write_text(lines)

        call_command("client_removals", "repeat", str(path))
        call_command("client_removals", "repeat", str(path))

        assert not SignedForm.objects.exists() and not TreatmentRecord.objects.exists()
        erasure = HealthDataErasure.objects.get()
        assert (erasure.erased_at, erasure.erased_by) == (erased_at, None)


class TestTheWithdrawnConsent:
    def test_the_owner_sees_it_until_the_data_is_gone(self, owner, natalia, keep):
        keep(1)
        withdraw(owner, natalia)

        rows = owner.get(RETENTION).json()["withdrawn"]
        assert [(row["client"], row["name"]) for row in rows] == [(natalia.pk, "Natalia Sowa")]

        remove(natalia, owner.user)

        assert owner.get(RETENTION).json()["withdrawn"] == []

    def test_a_new_form_takes_it_off_the_list(self, owner, natalia, device, keep, add_visit):
        keep(1)
        withdraw(owner, natalia)
        hand_over_again(device, add_visit(0, hour=13))
        sign(device)

        assert owner.get(RETENTION).json()["withdrawn"] == []


def test_a_person_with_the_flag_opens_sealed_forms(api_client_for, tenant_a, natalia, keep, owner):
    keep(1)
    remove(natalia, owner.user)
    client = api_client_for(
        tenant_a,
        role=Role.MANAGER,
        permissions=[Perm.TREATMENT_RECORDS, Perm.REMOVE_CLIENT_DATA, Perm.MANAGE_ALL_BOOKINGS],
    )

    assert client.get(form_url(SignedForm.objects.get())).status_code == 200


def test_the_visit_shows_a_record_only_while_it_is_kept(owner, natalia, keep):
    visit = keep(7)
    erase(owner, natalia)

    assert owner.get(VISIT, {"booking": visit.pk}).json()[0]["record"] is None
    assert hand_over(owner, visit).status_code == 400
