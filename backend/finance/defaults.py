"""The expense categories and revenue sources every business starts with, from the salon's Excel
sheet.

The Polish names are data: people rename, reorder and archive them like their own.
"""

import json
from pathlib import Path
from typing import TypedDict

from core.models import Tenant

from .models import ExpenseCategory, ExpenseGroup, RevenueSource, SystemCategory

DEFAULTS_FILE = Path(__file__).with_name("default_expense_categories.json")
REVENUE_SOURCES_FILE = Path(__file__).with_name("default_revenue_sources.json")


class DefaultGroup(TypedDict, total=False):
    name: str
    system_key: str
    categories: list[str]
    # The everyday ones the front desk pays from the cash box.
    cash_desk: list[str]
    # The category the app books refunds to clients under.
    refunds: str


class DefaultRevenueSource(TypedDict, total=False):
    name: str
    tracks_purchase_cost: bool
    system_key: str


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
        at_cash_desk = set(default.get("cash_desk", []))
        for category_position, name in enumerate(default.get("categories", [])):
            ExpenseCategory.objects.create(
                tenant=tenant,
                group=group,
                name=name,
                position=category_position,
                at_cash_desk=name in at_cash_desk,
            )
        if "refunds" in default:
            ExpenseCategory.objects.create(
                tenant=tenant,
                group=group,
                name=default["refunds"],
                position=len(default.get("categories", [])),
                system_key=SystemCategory.REFUNDS,
            )


def refunds_category(tenant: Tenant) -> ExpenseCategory:
    return ExpenseCategory.objects.for_tenant(tenant).get(system_key=SystemCategory.REFUNDS)


def default_revenue_sources() -> list[DefaultRevenueSource]:
    sources: list[DefaultRevenueSource] = json.loads(
        REVENUE_SOURCES_FILE.read_text(encoding="utf-8")
    )
    return sources


def create_default_revenue_sources(tenant: Tenant) -> None:
    for position, default in enumerate(default_revenue_sources()):
        RevenueSource.objects.create(
            tenant=tenant,
            name=default["name"],
            position=position,
            tracks_purchase_cost=default.get("tracks_purchase_cost", False),
            system_key=default.get("system_key", ""),
        )
