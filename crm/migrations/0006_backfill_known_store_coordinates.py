from django.db import migrations

from crm.known_coordinates import seed_known_coordinates


def backfill_store_coordinates(apps, schema_editor):
    Store = apps.get_model("crm", "Store")
    seed_known_coordinates(Store, schema_editor.connection.alias)


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0005_seed_store_coordinates"),
    ]

    operations = [
        migrations.RunPython(backfill_store_coordinates, migrations.RunPython.noop),
    ]
