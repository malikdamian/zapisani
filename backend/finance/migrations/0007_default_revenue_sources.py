import json
from pathlib import Path
from typing import Any

from django.db import migrations

DEFAULTS_FILE = Path(__file__).resolve().parent.parent / "default_revenue_sources.json"


def add_defaults_to_existing_tenants(apps: Any, schema_editor: Any) -> None:
    """New businesses get the sources from a signal; this covers the ones created before."""
    Tenant = apps.get_model("core", "Tenant")
    RevenueSource = apps.get_model("finance", "RevenueSource")
    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    for tenant in Tenant.objects.all():
        if RevenueSource.objects.filter(tenant=tenant).exists():
            continue
        for position, default in enumerate(defaults):
            RevenueSource.objects.create(
                tenant=tenant,
                name=default["name"],
                position=position,
                tracks_purchase_cost=default.get("tracks_purchase_cost", False),
            )


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0006_revenue"),
    ]

    operations = [
        migrations.RunPython(add_defaults_to_existing_tenants, migrations.RunPython.noop),
    ]
