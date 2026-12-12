from typing import Any

from django.db import migrations


def drop_redundant_cash_desk(apps: Any, schema_editor: Any) -> None:
    """Staff get ``cash_desk`` from their role now; an override that gave it is not needed.

    Overrides keep only the flags that differ from the role, so an existing staff member without
    an override gets the flag from the new default.
    """
    Membership = apps.get_model("core", "Membership")
    for membership in Membership.objects.filter(role="staff"):
        if membership.permission_overrides.get("cash_desk") is True:
            del membership.permission_overrides["cash_desk"]
            membership.save(update_fields=["permission_overrides"])


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_historicalmembership"),
    ]

    operations = [
        migrations.RunPython(drop_redundant_cash_desk, migrations.RunPython.noop),
    ]
