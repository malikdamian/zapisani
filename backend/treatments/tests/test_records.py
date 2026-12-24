import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking, BookingItem, BookingStatus
from clients.models import Client
from clients.removal import remove_client_data
from core.models import ROLE_PERMISSIONS, Membership, Perm, Role
from staff.models import StaffMember
from treatments.models import TreatmentRecord

RECORDS = reverse("treatment-record-list")
VISIT = reverse("treatment-record-visit")
PRODUCTS = reverse("treatment-record-products")

AREA = {
    "type": "field",
    "id": "area",
    "label": "Partia ciała",
    "value": "text",
    "required": True,
    "match": True,
}
ENERGY = {"type": "field", "id": "energy", "label": "Energia", "value": "number", "unit": "J/cm²"}
COOLING = {
    "type": "field",
    "id": "cooling",
    "label": "Chłodzenie",
    "value": "choice",
    "choices": ["zimne powietrze", "żel"],
}


def record_url(record_id, name="detail"):
    return reverse(f"treatment-record-{name}", kwargs={"pk": record_id})


@pytest.fixture
def basia(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Basia", last_name="Nowak")


@pytest.fixture
def natalia(tenant_a):
    return Client.objects.create(tenant=tenant_a, first_name="Natalia", last_name="Sowa")


@pytest.fixture
def laser_template(add_template, price_list):
    return add_template(
        kind="record",
        blocks=[AREA, ENERGY, COOLING],
        services=[price_list.legs.pk, price_list.armpits.pk],
        published=True,
    )


@pytest.fixture
def add_visit(tenant_a, natalia, basia, price_list):
    """A visit ``days`` ago, with one row for each service."""

    def add(days, *services, client=natalia, person=basia, status=BookingStatus.COMPLETED):
        booking = Booking.objects.create(tenant=tenant_a, client=client, status=status)
        start = timezone.now().replace(hour=9, minute=0) - dt.timedelta(days=days)
        for position, service in enumerate(services or [price_list.legs]):
            BookingItem.objects.create(
                tenant=tenant_a,
                booking=booking,
                position=position,
                service=service,
                staff_member=person,
                starts_at=start + dt.timedelta(hours=position),
                ends_at=start + dt.timedelta(hours=position + 1),
                duration_minutes=60,
                price=Decimal(100),
                is_active=booking.is_active,
            )
        return booking

    return add


@pytest.fixture
def add_record(owner):
    def add(booking, position=0, client=owner, **fields):
        item = booking.items.get(position=position)
        response = client.post(RECORDS, {"item": item.pk} | fields, format="json")
        assert response.status_code == 201, response.json()
        return response.json()

    return add


@pytest.fixture
def practitioner(api_client_for, tenant_a, basia):
    """Basia with the default permissions of staff and ``treatment_records``."""
    permissions = sorted({*ROLE_PERMISSIONS[Role.STAFF], Perm.TREATMENT_RECORDS})
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=permissions)
    basia.membership = Membership.objects.get(user=client.user)
    basia.save()
    return client


def legs(energy="16", **fields):
    return {"values": {"area": "łydki", "energy": energy}} | fields


def show(client, booking):
    response = client.get(VISIT, {"booking": booking.pk})
    assert response.status_code == 200, response.json()
    return response.json()


class TestSaving:
    def test_a_record_copies_labels_and_units(self, laser_template, add_visit, add_record):
        record = add_record(
            add_visit(0),
            values={"area": " łydki ", "energy": "16,50", "cooling": "żel"},
            products="żel chłodzący",
            reaction="slight_redness",
            notes="Skóra sucha.",
            next_time="Zmniejszyć energię przy kostkach.",
        )

        assert record["form_version"] == laser_template["current"]["id"]
        assert record["person"] == "Basia Nowak"
        assert record["service"] == "Laser łydki"
        assert [(row["label"], row["value"], row["unit"]) for row in record["values"]] == [
            ("Partia ciała", "łydki", None),
            ("Energia", "16.5", "J/cm²"),
            ("Chłodzenie", "żel", None),
        ]

    def test_wrong_values_are_explained_by_field(self, owner, laser_template, add_visit):
        item = add_visit(0).items.get()

        response = owner.post(
            RECORDS,
            {"item": item.pk, "values": {"energy": "dużo", "cooling": "lód"}},
            format="json",
        )

        assert response.status_code == 400
        assert response.json()["values"] == {
            "area": ["Uzupełnij to pole."],
            "energy": ["Podaj liczbę."],
            "cooling": ["Wybierz jedną z opcji."],
        }

    def test_a_service_without_a_template_has_only_the_common_fields(
        self, owner, add_visit, add_record, price_list
    ):
        booking = add_visit(0, price_list.henna)
        assert show(owner, booking)[0]["blocks"] == []

        record = add_record(booking, values={"area": "brwi"}, products="henna")

        assert (record["form_version"], record["values"]) == (None, [])
        assert record["products"] == "henna"

    def test_an_empty_record_is_refused(self, owner, add_visit, price_list):
        item = add_visit(0, price_list.henna).items.get()

        response = owner.post(RECORDS, {"item": item.pk, "notes": "  "}, format="json")

        assert response.json() == {"detail": "Uzupełnij przynajmniej jedno pole."}

    def test_a_version_approved_while_typing_does_not_lose_the_values(
        self, owner, laser_template, add_visit, add_record
    ):
        url = reverse("form-template-detail", kwargs={"pk": laser_template["id"]})
        owner.patch(url, {"blocks": [AREA]}, format="json")
        owner.post(reverse("form-template-publish", kwargs={"pk": laser_template["id"]}))

        record = add_record(add_visit(0), **legs(form_version=laser_template["current"]["id"]))

        assert [row["id"] for row in record["values"]] == ["area", "energy"]

    def test_only_visits_that_take_place_from_their_day_on(self, owner, laser_template, add_visit):
        tomorrow = add_visit(-1, status=BookingStatus.SCHEDULED).items.get()
        cancelled = add_visit(1, status=BookingStatus.CANCELLED_CLIENT).items.get()

        for item in (tomorrow, cancelled):
            response = owner.post(RECORDS, {"item": item.pk} | legs(), format="json")
            assert response.status_code == 400
        assert not TreatmentRecord.objects.exists()


class TestTwoPeopleAtOnce:
    def test_a_second_record_of_the_same_service_is_refused(
        self, owner, laser_template, add_visit, add_record
    ):
        booking = add_visit(0)
        first = add_record(booking, **legs())

        response = owner.post(RECORDS, {"item": booking.items.get().pk} | legs("20"), format="json")

        assert response.status_code == 409
        assert response.json() == first

    def test_a_correction_from_an_old_version_is_refused(
        self, owner, laser_template, add_visit, add_record
    ):
        record = add_record(add_visit(0), **legs())
        url = record_url(record["id"])

        assert owner.patch(url, {"version": 1, "notes": "A"}, format="json").status_code == 200
        response = owner.patch(url, {"version": 1, "notes": "B"}, format="json")

        assert response.status_code == 409
        assert (response.json()["notes"], response.json()["version"]) == ("A", 2)

    def test_a_correction_stays_in_the_history(self, owner, laser_template, add_visit, add_record):
        record = add_record(add_visit(0), **legs(), products="żel")
        owner.patch(
            record_url(record["id"]),
            {"version": 1, "values": {"area": "łydki", "energy": "15"}},
            format="json",
        )

        entry = owner.get(record_url(record["id"], "history")).json()[0]

        assert [(c["label"], c["old"], c["new"]) for c in entry["changes"]] == [
            ("Energia", "16 J/cm²", "15 J/cm²")
        ]


class TestEarlierRecords:
    def test_the_same_service_comes_first_then_the_same_template(
        self, owner, laser_template, add_visit, add_record, price_list
    ):
        oldest = add_record(add_visit(60), **legs("14"))
        middle = add_record(add_visit(30), **legs("15"))
        armpits = add_record(add_visit(10, price_list.armpits), values={"area": "pachy"})
        today = add_visit(0, price_list.legs, price_list.armpits)

        first, second = show(owner, today)

        assert [row["id"] for row in first["earlier"]] == [
            armpits["id"],
            middle["id"],
            oldest["id"],
        ]
        assert first["last"] == middle["id"]
        assert second["last"] == armpits["id"]
        assert first["record"] is None
        assert [block["id"] for block in first["blocks"]] == ["area", "energy", "cooling"]

    def test_another_service_of_the_template_is_better_than_nothing(
        self, owner, laser_template, add_visit, add_record, price_list
    ):
        armpits = add_record(add_visit(10, price_list.armpits), values={"area": "pachy"})

        assert show(owner, add_visit(0))[0]["last"] == armpits["id"]

    def test_other_clients_templates_and_visits_are_left_out(
        self, tenant_a, owner, laser_template, add_visit, add_record, price_list
    ):
        zofia = Client.objects.create(tenant=tenant_a, first_name="Zofia")
        add_record(add_visit(20, client=zofia), **legs())
        add_record(add_visit(15, price_list.henna), products="henna")
        cancelled = add_visit(12)
        add_record(cancelled, **legs())
        cancelled.status = BookingStatus.CANCELLED_CLIENT
        cancelled.save()
        today = add_visit(0, price_list.legs, price_list.armpits)
        add_record(today, **legs())
        later = add_visit(-7, status=BookingStatus.SCHEDULED)

        rows = show(owner, today)

        assert [row["earlier"] for row in rows] == [[], []]
        assert rows[0]["record"]["values"][0]["value"] == "łydki"
        assert len(show(owner, later)[0]["earlier"]) == 1

    def test_a_record_from_before_the_template_still_counts(
        self, owner, add_visit, add_record, add_template, price_list
    ):
        plain = add_record(add_visit(30), next_time="Mniejsza energia.")
        add_template(kind="record", blocks=[AREA], services=[price_list.legs.pk], published=True)

        row = show(owner, add_visit(0))[0]

        assert (row["last"], row["earlier"][0]["next_time"]) == (plain["id"], "Mniejsza energia.")


class TestPermissions:
    @pytest.mark.parametrize("role", [Role.RECEPTION, Role.STAFF])
    def test_others_do_not_see_records(self, api_client_for, tenant_a, add_visit, add_record, role):
        booking = add_visit(0)
        record = add_record(booking, products="żel")
        client = api_client_for(tenant_a, role=role)

        assert client.get(VISIT, {"booking": booking.pk}).status_code == 403
        assert client.get(PRODUCTS).status_code == 403
        assert client.get(record_url(record["id"], "history")).status_code == 403
        assert client.post(RECORDS, {}, format="json").status_code == 403
        assert client.patch(record_url(record["id"]), {}, format="json").status_code == 403

    def test_own_visits_with_earlier_records_by_anyone(
        self, tenant_a, practitioner, laser_template, add_visit, add_record
    ):
        dorota = StaffMember.objects.create(tenant=tenant_a, first_name="Dorota")
        theirs = add_visit(30, person=dorota)
        earlier = add_record(theirs, **legs("15"))
        own = add_visit(0)

        assert show(practitioner, own)[0]["earlier"] == [earlier]
        add_record(own, client=practitioner, **legs())

        # The visit itself and the record of it stay closed.
        assert practitioner.get(VISIT, {"booking": theirs.pk}).status_code == 404
        patch = practitioner.patch(
            record_url(earlier["id"]), {"version": 1, "notes": "x"}, format="json"
        )
        assert patch.status_code == 404
        item = add_visit(1, person=dorota).items.get()
        assert practitioner.post(RECORDS, {"item": item.pk}, format="json").status_code == 404

    def test_no_phone_and_no_prices(self, practitioner, natalia, add_visit, add_record):
        natalia.phone = "+48601234567"
        natalia.save()
        add_record(add_visit(30), products="żel")

        response = practitioner.get(VISIT, {"booking": add_visit(0).pk})

        assert b"601234567" not in response.content
        assert b"price" not in response.content

    def test_another_business_is_closed(self, api_client_for, tenant_b, add_visit, add_record):
        booking = add_visit(0)
        add_record(booking, products="żel")
        other = api_client_for(tenant_b)

        assert other.get(VISIT, {"booking": booking.pk}).status_code == 400
        response = other.post(RECORDS, {"item": booking.items.get().pk}, format="json")
        assert response.status_code == 400
        assert other.get(PRODUCTS).json() == []


def test_products_are_suggested_by_use(owner, add_visit, add_record):
    add_record(add_visit(3), products="Krem SPF 50, żel chłodzący")
    add_record(add_visit(2), products="Żel chłodzący")
    add_record(add_visit(1), products="żel chłodzący, , maska")

    assert owner.get(PRODUCTS).json()[0] == "żel chłodzący"
    assert sorted(owner.get(PRODUCTS).json()) == ["Krem SPF 50", "maska", "żel chłodzący"]


class TestTheVisitKeepsItsRecord:
    @pytest.fixture
    def visit(self, add_visit, add_record, price_list):
        booking = add_visit(0, price_list.legs, price_list.henna, status=BookingStatus.CONFIRMED)
        add_record(booking, products="żel")
        return booking

    def change(self, owner, booking, **changes):
        url = reverse("booking-detail", kwargs={"pk": booking.pk})
        data = {"version": booking.version, "accept_warnings": True} | changes
        return owner.patch(url, data, format="json")

    def item(self, booking, position, **fields):
        row = booking.items.get(position=position)
        return {
            "service": row.service_id,
            "staff_member": row.staff_member_id,
            "starts_at": row.starts_at.isoformat(),
            "duration_minutes": 60,
        } | fields

    def test_the_service_cannot_be_dropped_or_changed(self, owner, visit, price_list):
        for items in (
            [self.item(visit, 1)],
            [self.item(visit, 0, service=price_list.armpits.pk), self.item(visit, 1)],
        ):
            response = self.change(owner, visit, items=items)

            assert response.status_code == 400
            assert "Laser łydki" in str(response.json()["items"])
        assert TreatmentRecord.objects.get().item.service == price_list.legs

    def test_other_services_can_change(self, owner, visit, price_list):
        response = self.change(owner, visit, items=[self.item(visit, 0)])

        assert response.status_code == 200, response.json()
        assert TreatmentRecord.objects.get().item.booking == visit

    def test_the_client_cannot_change(self, tenant_a, owner, visit):
        zofia = Client.objects.create(tenant=tenant_a, first_name="Zofia")

        response = self.change(owner, visit, client=zofia.pk)

        assert response.status_code == 400
        assert "client" in response.json()


def test_removing_a_client_clears_the_records_and_their_history(
    owner, laser_template, natalia, add_visit, add_record
):
    record = add_record(
        add_visit(40), **legs(), products="żel", reaction="swelling", notes="a", next_time="b"
    )

    remove_client_data(natalia, requested_on=timezone.localdate(), user=owner.user)

    saved = TreatmentRecord.objects.get(pk=record["id"])
    for row in (saved, *TreatmentRecord.history.filter(id=saved.pk)):
        assert row.values == []
        assert (row.products, row.reaction, row.notes, row.next_time) == ("", "", "", "")
