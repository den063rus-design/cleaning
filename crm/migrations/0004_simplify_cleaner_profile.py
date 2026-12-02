from django.db import migrations, models


def combine_existing_names(apps, schema_editor):
    Cleaner = apps.get_model("crm", "Cleaner")
    database = schema_editor.connection.alias
    for cleaner in Cleaner.objects.using(database).all().iterator():
        if cleaner.display_name.strip():
            continue
        full_name = " ".join(part.strip() for part in (cleaner.last_name, cleaner.first_name, cleaner.middle_name) if part and part.strip())
        if full_name:
            Cleaner.objects.using(database).filter(pk=cleaner.pk).update(display_name=full_name)


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0003_short_ts_label"),
    ]

    operations = [
        migrations.RunPython(combine_existing_names, migrations.RunPython.noop),
        migrations.RemoveField(model_name="cleaner", name="middle_name"),
        migrations.RemoveField(model_name="cleaner", name="first_name"),
        migrations.RemoveField(model_name="cleaner", name="last_name"),
        migrations.RemoveField(model_name="cleaner", name="photo"),
        migrations.AlterField(
            model_name="cleaner",
            name="display_name",
            field=models.CharField(max_length=255, verbose_name="ФИО"),
        ),
        migrations.AlterModelOptions(
            name="cleaner",
            options={"ordering": ["display_name"], "verbose_name": "уборщик", "verbose_name_plural": "уборщики"},
        ),
    ]
