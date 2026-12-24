import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking, BookingItem, BookingStatus
from clients.models import Client
from messaging.templates import messaging_settings
from services.models import Service, ServiceCategory
from staff.models import StaffMember

TEMPLATES = reverse("form-template-list")
CURRENT = reverse("signing-current")

QUESTION = {"type": "question", "id": "pregnancy", "text": "Czy jest Pani w ciąży?", "flag": "yes"}
CONSENT = {
    "type": "statement",
    "id": "treatment_consent",
    "text": "Zgadzam się na zabieg: {zabieg}.",
    "required": True,
}

HEALTH = {
    "type": "statement",
    "id": "health_data",
    "text": "Zgadzam się na zapisanie informacji o zdrowiu.",
    "required": True,
}
GUARDIAN_HEALTH = HEALTH | {"id": "guardian_health_data", "signer": "guardian"}


def template_url(template_id, name="detail"):
    return reverse(f"form-template-{name}", kwargs={"pk": template_id})


def forms_url(booking, name=""):
    return reverse(f"visit-forms{name}", kwargs={"pk": booking.pk})


def hand_over(client, booking, mode="device"):
    return client.post(forms_url(booking, "-hand-over"), {"mode": mode}, format="json")


@pytest.fixture
def price_list(tenant_a):
    laser = ServiceCategory.objects.create(tenant=tenant_a, name="Laser")
    brows = ServiceCategory.objects.create(tenant=tenant_a, name="Brwi", position=1)

    def service(category, name):
        return Service.objects.create(
            tenant=tenant_a, category=category, name=name, price=Decimal(100)
        )

    return SimpleNamespace(
        laser=laser,
        legs=service(laser, "Laser łydki"),
        armpits=service(laser, "Laser pachy"),
        henna=service(brows, "Henna brwi"),
    )


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def fill_salon_data(tenant_a):
    """The address and phone of the salon, which the forms can use."""

    def fill(address="Lipowa 1, Kraków", phone="221234567"):
        settings = messaging_settings(tenant_a)
        settings.salon_address, settings.salon_phone = address, phone
        settings.save()

    return fill


@pytest.fixture
def add_template(owner):
    """Creates a template through the API; ``published=True`` also approves it."""

    def add(*, published=False, **fields):
        data = {"kind": "consent", "name": "Epilacja laserowa", "blocks": [QUESTION, CONSENT]}
        response = owner.post(TEMPLATES, data | fields, format="json")
        assert response.status_code == 201, response.json()
        template = response.json()
        if published:
            response = owner.post(template_url(template["id"], "publish"))
            assert response.status_code == 200, response.json()
            template = response.json()
        return template

    return add


@pytest.fixture
def basia(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Basia", last_name="Nowak")


@pytest.fixture
def natalia(tenant_a):
    return Client.objects.create(tenant=tenant_a, first_name="Natalia", last_name="Sowa")


@pytest.fixture
def add_visit(tenant_a, natalia, basia, price_list):
    """A visit ``days`` ago, with one row for each service."""

    def add(days, *services, client=natalia, person=basia, status=BookingStatus.COMPLETED, hour=9):
        booking = Booking.objects.create(tenant=tenant_a, client=client, status=status)
        # The day in the salon: in UTC it is still yesterday for an hour or two after midnight.
        start = timezone.localtime().replace(hour=hour, minute=0) - dt.timedelta(days=days)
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
def common(add_template):
    return add_template(
        kind="common", name="Wspólna część", blocks=[HEALTH, GUARDIAN_HEALTH], published=True
    )


@pytest.fixture
def laser(add_template, price_list, common):
    return add_template(services=[price_list.legs.pk, price_list.armpits.pk], published=True)


@pytest.fixture
def visit(add_visit, laser):
    return add_visit(0, status=BookingStatus.CONFIRMED)
