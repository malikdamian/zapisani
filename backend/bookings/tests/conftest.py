import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from clients.models import Client
from core.models import Tenant
from scheduling.models import WorkShift
from services.models import Resource, ResourceType, Service, ServiceCategory
from staff.models import StaffMember, StaffService, StaffStation

WARSAW = ZoneInfo("Europe/Warsaw")
# A Monday far enough ahead to count as the future for every test.
MONDAY = dt.date(2027, 3, 15)


def at(hour: int, minute: int = 0, date: dt.date = MONDAY) -> dt.datetime:
    return dt.datetime(date.year, date.month, date.day, hour, minute, tzinfo=WARSAW)


@dataclass
class Salon:
    tenant: Tenant
    ania: StaffMember
    ola: StaffMember
    manicure: Service
    pedicure: Service
    consultation: Service
    tables: ResourceType
    table_1: Resource
    table_2: Resource
    zofia: Client
    iwona: Client

    def shift(self, person, date=MONDAY, start=dt.time(9), end=dt.time(17)) -> WorkShift:
        return WorkShift.objects.create(
            tenant=self.tenant, staff_member=person, date=date, start_time=start, end_time=end
        )


@pytest.fixture
def salon(tenant_a) -> Salon:
    """Two manicurists working on MONDAY 9-17, each with her own table of two."""
    category = ServiceCategory.objects.create(tenant=tenant_a, name="Manicure")
    tables = ResourceType.objects.create(tenant=tenant_a, name="Manicure")
    table_1 = Resource.objects.create(tenant=tenant_a, resource_type=tables, name="Manicure 1")
    table_2 = Resource.objects.create(tenant=tenant_a, resource_type=tables, name="Manicure 2")

    def service(name, minutes, price, resource_type=None):
        return Service.objects.create(
            tenant=tenant_a,
            category=category,
            name=name,
            duration_minutes=minutes,
            price=Decimal(price),
            resource_type=resource_type,
        )

    manicure = service("Manicure hybrydowy", 60, "120", tables)
    pedicure = service("Pedicure", 90, "150")
    consultation = service("Konsultacja", None, "0")
    ania = StaffMember.objects.create(tenant=tenant_a, first_name="Ania", last_name="Kowal")
    ola = StaffMember.objects.create(tenant=tenant_a, first_name="Ola", last_name="Nowak")
    for person in (ania, ola):
        for item in (manicure, consultation):
            StaffService.objects.create(tenant=tenant_a, staff_member=person, service=item)
    StaffStation.objects.create(
        tenant=tenant_a, staff_member=ania, resource_type=tables, resource=table_2
    )
    salon = Salon(
        tenant=tenant_a,
        ania=ania,
        ola=ola,
        manicure=manicure,
        pedicure=pedicure,
        consultation=consultation,
        tables=tables,
        table_1=table_1,
        table_2=table_2,
        zofia=Client.objects.create(tenant=tenant_a, first_name="Zofia", last_name="Lis"),
        iwona=Client.objects.create(tenant=tenant_a, first_name="Iwona", last_name="Wrona"),
    )
    salon.shift(ania)
    salon.shift(ola)
    return salon
