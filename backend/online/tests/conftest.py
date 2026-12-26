import datetime as dt

import pytest

from bookings.tests.conftest import at, salon  # noqa: F401
from online.models import OnlineBookingSettings
from staff.models import StaffService


@pytest.fixture
def clock(monkeypatch):
    """It is MONDAY, 8:00 in Warsaw, for the free hours."""
    monkeypatch.setattr("online.times.timezone.now", lambda: at(8).astimezone(dt.UTC))


@pytest.fixture
def page(salon, clock):  # noqa: F811
    """The open page of Salon A: Ania and Ola do a manicure, only Ania a pedicure."""
    for service in (salon.manicure, salon.pedicure):
        service.is_online_bookable = True
        service.save()
    StaffService.objects.create(
        tenant=salon.tenant, staff_member=salon.ania, service=salon.pedicure
    )
    for person in (salon.ania, salon.ola):
        person.bookable_online = True
        person.save()
    salon.online = OnlineBookingSettings.objects.create(
        tenant=salon.tenant, is_enabled=True, terms="Regulamin", privacy_notice="Dane"
    )
    return salon
