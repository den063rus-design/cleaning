from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0006_backfill_known_store_coordinates"),
    ]

    operations = [
        migrations.AlterField(
            model_name="cleaner",
            name="is_cleaner",
            field=models.BooleanField(default=True, verbose_name="Доступен в расписании ТС"),
        ),
        migrations.AlterModelOptions(
            name="cleaner",
            options={"ordering": ["display_name"], "verbose_name": "ТС", "verbose_name_plural": "ТС"},
        ),
        migrations.AlterModelOptions(
            name="cleanerstore",
            options={
                "ordering": ["store__city__name", "store__name"],
                "verbose_name": "привязка ТС к магазину",
                "verbose_name_plural": "привязки ТС к магазинам",
            },
        ),
        migrations.AlterField(
            model_name="scheduleentry",
            name="cleaner",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="schedule_entries",
                to="crm.cleaner",
                verbose_name="ТС",
            ),
        ),
    ]
