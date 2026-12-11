"""Station units follow the count people set for their type (SVC-1)."""

import re

from django.db import transaction

from .models import Resource, ResourceType

MAX_UNITS = 50


def set_unit_count(station_type: ResourceType, count: int) -> None:
    """Adds stations or archives the last ones until the type has ``count`` active stations.

    Archived stations come back before new ones are made, so a station taken away by mistake
    keeps its name and history.
    """
    with transaction.atomic():
        units = list(station_type.units.select_for_update().order_by("pk"))
        active = [unit for unit in units if not unit.is_archived]
        for unit in reversed(active[count:]):
            unit.is_archived = True
            unit.save()
        missing = count - len(active)
        if missing <= 0:
            return
        taken = {unit.name.lower() for unit in active}
        for unit in [unit for unit in units if unit.is_archived][:missing]:
            if unit.name.lower() in taken:
                unit.name = _free_name(station_type, taken)
            unit.is_archived = False
            unit.save()
            taken.add(unit.name.lower())
            missing -= 1
        for _ in range(missing):
            name = _free_name(station_type, taken)
            Resource.objects.create(
                tenant=station_type.tenant, resource_type=station_type, name=name
            )
            taken.add(name.lower())


def rename_units(station_type: ResourceType, old_name: str) -> None:
    """Stations that still have their default name ("Manicure 2") follow a new type name."""
    default_name = re.compile(rf"{re.escape(old_name)} (\d+)", re.IGNORECASE)
    units = list(station_type.units.order_by("pk"))
    taken = {unit.name.lower() for unit in units if not unit.is_archived}
    for unit in units:
        match = default_name.fullmatch(unit.name)
        new_name = f"{station_type.name} {match[1]}" if match else None
        if new_name is None or new_name == unit.name:
            continue
        if not unit.is_archived:
            if new_name.lower() in taken - {unit.name.lower()}:
                continue
            taken = (taken - {unit.name.lower()}) | {new_name.lower()}
        unit.name = new_name
        unit.save()


def _free_name(station_type: ResourceType, taken: set[str]) -> str:
    number = 1
    while f"{station_type.name} {number}".lower() in taken:
        number += 1
    return f"{station_type.name} {number}"
