from typing import Any

from django.db import migrations

# The default names (default_revenue_sources.json); people may have renamed them since.
KEYS = {"zabiegi": "treatments", "sprzedaż kosmetyków": "products"}
VOUCHERS = "Sprzedaż voucherów"


def mark_system_sources(apps: Any, schema_editor: Any) -> None:
    """Checkout finds its sources by key (ADR 009): the default ones get their keys and every
    business gets a source for vouchers sold. A missing source is added at the end."""
    Tenant = apps.get_model("core", "Tenant")
    RevenueSource = apps.get_model("finance", "RevenueSource")
    names = {"treatments": "Zabiegi", "products": "Sprzedaż kosmetyków", "vouchers": VOUCHERS}
    for tenant in Tenant.objects.all():
        sources = RevenueSource.objects.filter(tenant=tenant)
        for source in sources:
            key = KEYS.get(source.name.casefold())
            if key and not sources.filter(system_key=key).exists():
                source.system_key = key
                source.is_archived = False
                source.save(update_fields=["system_key", "is_archived"])
        for key, name in names.items():
            if sources.filter(system_key=key).exists():
                continue
            if sources.filter(name__iexact=name).exists():
                name = f"{name} (rozliczenia)"
            last = sources.order_by("-position").first()
            RevenueSource.objects.create(
                tenant=tenant,
                name=name,
                system_key=key,
                tracks_purchase_cost=key == "products",
                position=last.position + 1 if last else 0,
            )


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0010_revenue_sale_and_system_sources"),
    ]

    operations = [
        migrations.RunPython(mark_system_sources, migrations.RunPython.noop),
    ]
