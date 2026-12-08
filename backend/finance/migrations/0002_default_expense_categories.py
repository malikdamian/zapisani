import json
from pathlib import Path
from typing import Any

from django.db import migrations

DEFAULTS_FILE = Path(__file__).resolve().parent.parent / "default_expense_categories.json"


def add_defaults_to_existing_tenants(apps: Any, schema_editor: Any) -> None:
    """New businesses get the set from a signal; this covers the ones created before."""
    Tenant = apps.get_model("core", "Tenant")
    ExpenseGroup = apps.get_model("finance", "ExpenseGroup")
    ExpenseCategory = apps.get_model("finance", "ExpenseCategory")
    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    for tenant in Tenant.objects.all():
        if ExpenseGroup.objects.filter(tenant=tenant).exists():
            continue
        for position, default in enumerate(defaults):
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


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_historicalmembership"),
        ("finance", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_defaults_to_existing_tenants, migrations.RunPython.noop),
    ]
