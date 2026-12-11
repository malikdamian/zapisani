import datetime as dt

from django.db import migrations

# Mon-Fri 8:00-19:00, Sat 9:00-15:00, Sun closed (a copy, so later changes keep this migration).
HOURS = [(day, dt.time(8), dt.time(19), False) for day in range(5)] + [
    (5, dt.time(9), dt.time(15), False),
    (6, dt.time(9), dt.time(15), True),
]


def default_hours(apps, schema_editor):
    Tenant = apps.get_model("core", "Tenant")
    OpeningHours = apps.get_model("scheduling", "OpeningHours")
    ScheduleSettings = apps.get_model("scheduling", "ScheduleSettings")
    for tenant in Tenant.objects.all():
        known = set(
            OpeningHours.objects.filter(tenant=tenant).values_list("weekday", flat=True)
        )
        for weekday, opens_at, closes_at, is_closed in HOURS:
            if weekday not in known:
                OpeningHours.objects.create(
                    tenant=tenant,
                    weekday=weekday,
                    opens_at=opens_at,
                    closes_at=closes_at,
                    is_closed=is_closed,
                )
        ScheduleSettings.objects.get_or_create(tenant=tenant)


class Migration(migrations.Migration):
    dependencies = [
        ("scheduling", "0001_opening_hours"),
    ]

    operations = [
        migrations.RunPython(default_hours, migrations.RunPython.noop),
    ]
