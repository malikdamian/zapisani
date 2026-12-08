"""The expense groups and categories every business starts with, from the salon's Excel sheet.

The Polish names are data: people rename, reorder and archive them like their own.
"""

import json
from pathlib import Path
from typing import TypedDict

from core.models import Tenant

from .models import ExpenseCategory, ExpenseGroup

DEFAULTS_FILE = Path(__file__).with_name("default_expense_categories.json")


class DefaultGroup(TypedDict, total=False):
    name: str
    system_key: str
    categories: list[str]


def default_expense_groups() -> list[DefaultGroup]:
    groups: list[DefaultGroup] = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    return groups


def create_default_expense_categories(tenant: Tenant) -> None:
    for position, default in enumerate(default_expense_groups()):
        group = ExpenseGroup.objects.create(
            tenant=tenant,
            name=default["name"],
            position=position,
            system_key=default.get("system_key", ""),
        )
        for category_position, name in enumerate(default.get("categories", [])):
            ExpenseCategory.objects.create(
                tenant=tenant, group=group, name=name, position=category_position
            )
