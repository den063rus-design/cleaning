from django.db import migrations, models


def mark_stores_with_janitor(apps, schema_editor):
    Store = apps.get_model("crm", "Store")
    CleanerStore = apps.get_model("crm", "CleanerStore")
    database = schema_editor.connection.alias
    store_ids = CleanerStore.objects.using(database).filter(
        is_active=True,
        cleaner__isnull=False,
        role="janitor",
    ).values_list("store_id", flat=True).distinct()
    Store.objects.using(database).filter(pk__in=store_ids).update(needs_janitor=True)


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0007_update_ts_labels"),
    ]

    operations = [
        migrations.AddField(
            model_name="store",
            name="needs_janitor",
            field=models.BooleanField(default=False, verbose_name="Нужен дворник"),
        ),
        migrations.RunPython(mark_stores_with_janitor, migrations.RunPython.noop),
    ]
