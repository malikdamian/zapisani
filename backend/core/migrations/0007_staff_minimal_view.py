from typing import Any

from django.db import migrations

NO_LONGER_STAFF_DEFAULTS = (
    "cash_desk",
    "manage_clients",
    "manage_own_bookings",
    "edit_own_schedule",
)


def keep_exceptions(apps: Any, schema_editor: Any) -> None:
    """Overrides keep only the flags that differ from the role, so staff get the new defaults.

    A flag taken away from one staff member is now taken away from all of them. Whoever else had
    ``cash_desk`` taken away could not check out visits, which has its own flag now.
    """
    Membership = apps.get_model("core", "Membership")
    for membership in Membership.objects.exclude(role="owner"):
        overrides = dict(membership.permission_overrides)
        if membership.role == "staff":
            for flag in NO_LONGER_STAFF_DEFAULTS:
                if overrides.get(flag) is False:
                    del overrides[flag]
        elif overrides.get("cash_desk") is False:
            overrides["close_visits"] = False
        if overrides != membership.permission_overrides:
            membership.permission_overrides = overrides
            membership.save(update_fields=["permission_overrides"])


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0006_staff_cash_desk"),
    ]

    operations = [
        migrations.RunPython(keep_exceptions, migrations.RunPython.noop),
    ]
