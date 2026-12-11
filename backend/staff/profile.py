"""A person's services, own stations and place in the calendar (SVC-4).

Links are created and deleted one by one, so their history keeps every change.
"""

from collections.abc import Iterable
from typing import Literal

from django.db import transaction
from django.db.models import Max

from core.models import Tenant
from services.models import Resource, Service

from .models import PALETTE, StaffMember, StaffService, StaffStation


def next_color(tenant: Tenant) -> str:
    """The next colour of the palette, so new people get different colours."""
    return PALETTE[StaffMember.objects.for_tenant(tenant).count() % len(PALETTE)]


def next_position(tenant: Tenant) -> int:
    highest: int | None = StaffMember.objects.for_tenant(tenant).aggregate(highest=Max("position"))[
        "highest"
    ]
    return 0 if highest is None else highest + 1


def set_services(member: StaffMember, services: Iterable[Service]) -> None:
    """Makes ``services`` the person's services. Links to archived services stay."""
    wanted = {service.pk: service for service in services}
    linked = set()
    for link in member.service_links.select_related("service"):
        if link.service_id in wanted or link.service.is_archived:
            linked.add(link.service_id)
        else:
            link.delete()
    for pk, service in wanted.items():
        if pk not in linked:
            StaffService.objects.create(tenant=member.tenant, staff_member=member, service=service)


def set_stations(member: StaffMember, stations: Iterable[Resource]) -> None:
    """Makes ``stations`` the person's own stations, at most one of each type."""
    wanted = {station.resource_type_id: station for station in stations}
    for link in member.station_links.all():
        station = wanted.pop(link.resource_type_id, None)
        if station is None:
            link.delete()
        elif link.resource_id != station.pk:
            link.resource = station
            link.save()
    for station in wanted.values():
        StaffStation.objects.create(
            tenant=member.tenant,
            staff_member=member,
            resource_type_id=station.resource_type_id,
            resource=station,
        )


def move(member: StaffMember, direction: Literal["up", "down"]) -> None:
    """Swaps the person with the nearest one of the same status (active or not)."""
    with transaction.atomic():
        people = list(
            StaffMember.objects.for_tenant(member.tenant)
            .select_for_update()
            .order_by("position", "first_name", "last_name", "pk")
        )
        same_status = [other for other in people if other.is_active == member.is_active]
        index = next(i for i, other in enumerate(same_status) if other.pk == member.pk)
        neighbour = index - 1 if direction == "up" else index + 1
        if not 0 <= neighbour < len(same_status):
            return
        first = next(i for i, other in enumerate(people) if other.pk == member.pk)
        second = next(i for i, other in enumerate(people) if other.pk == same_status[neighbour].pk)
        people[first], people[second] = people[second], people[first]
        for position, other in enumerate(people):
            if other.position != position:
                other.position = position
                other.save(update_fields=["position", "updated_at"])
