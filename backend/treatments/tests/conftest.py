from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse

from services.models import Service, ServiceCategory

TEMPLATES = reverse("form-template-list")

QUESTION = {"type": "question", "id": "pregnancy", "text": "Czy jest Pani w ciąży?", "flag": "yes"}
CONSENT = {
    "type": "statement",
    "id": "treatment_consent",
    "text": "Zgadzam się na zabieg: {zabieg}.",
    "required": True,
}


def template_url(template_id, name="detail"):
    return reverse(f"form-template-{name}", kwargs={"pk": template_id})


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
