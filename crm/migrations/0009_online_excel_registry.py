from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0008_store_needs_janitor"),
    ]

    operations = [
        migrations.AddField(
            model_name="registrysource",
            name="sheet_name",
            field=models.CharField(blank=True, max_length=255, verbose_name="Лист книги Excel"),
        ),
        migrations.AddField(
            model_name="registrysource",
            name="row_number",
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name="Номер строки Excel"),
        ),
        migrations.CreateModel(
            name="RegistryWorkbook",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("original_name", models.CharField(max_length=255, verbose_name="Имя исходного файла")),
                ("sheet_name", models.CharField(max_length=255, verbose_name="Активный лист")),
                ("content", models.BinaryField(verbose_name="Содержимое книги Excel")),
                ("revision", models.PositiveBigIntegerField(default=1, verbose_name="Версия книги")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Последнее изменение")),
                ("city", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="registry_workbook", to="crm.city", verbose_name="Город")),
            ],
            options={
                "verbose_name": "книга Excel реестра",
                "verbose_name_plural": "книги Excel реестра",
                "ordering": ["city__name"],
            },
        ),
    ]
