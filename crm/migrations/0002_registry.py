# Миграция реестра с сохранением существующих записей и связей.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='RegistryImport',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Загружен')),
                ('applied_at', models.DateTimeField(blank=True, null=True, verbose_name='Подтверждён')),
                ('data', models.JSONField(default=dict, verbose_name='Предварительный разбор')),
                ('result', models.JSONField(default=dict, verbose_name='Результат')),
            ],
            options={
                'verbose_name': 'предварительный импорт',
                'verbose_name_plural': 'предварительные импорты',
            },
        ),
        migrations.CreateModel(
            name='RegistrySource',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(max_length=64, unique=True, verbose_name='Ключ строки источника')),
                ('snapshot', models.JSONField(default=dict, verbose_name='Исходные значения')),
            ],
            options={
                'verbose_name': 'связь со строкой Excel',
                'verbose_name_plural': 'связи со строками Excel',
            },
        ),
        migrations.RemoveConstraint(
            model_name='cleanerstore',
            name='unique_cleaner_store_link',
        ),
        migrations.AddField(
            model_name='cleaner',
            name='display_name',
            field=models.CharField(blank=True, max_length=255, verbose_name='ФИО или введённое имя'),
        ),
        migrations.AddField(
            model_name='cleaner',
            name='is_cleaner',
            field=models.BooleanField(default=True, verbose_name='Доступен в календаре уборщиков'),
        ),
        migrations.AddField(
            model_name='cleaner',
            name='stores',
            field=models.ManyToManyField(blank=True, related_name='cleaners', through='crm.CleanerStore', to='crm.store', verbose_name='Магазины'),
        ),
        migrations.AddField(
            model_name='cleanerstore',
            name='employment',
            field=models.CharField(choices=[('unknown', 'Не указано'), ('official', 'Официально'), ('gph', 'ГПХ'), ('unofficial', 'Неофициально')], default='unknown', max_length=12, verbose_name='Трудоустройство'),
        ),
        migrations.AddField(
            model_name='cleanerstore',
            name='individual_schedule',
            field=models.TextField(blank=True, verbose_name='Индивидуальный режим'),
        ),
        migrations.AddField(
            model_name='cleanerstore',
            name='is_active',
            field=models.BooleanField(default=True, verbose_name='Действующая привязка'),
        ),
        migrations.AddField(
            model_name='cleanerstore',
            name='note',
            field=models.TextField(blank=True, verbose_name='Примечание к работе в магазине'),
        ),
        migrations.AddField(
            model_name='cleanerstore',
            name='review_notes',
            field=models.TextField(blank=True, verbose_name='Требует проверки'),
        ),
        migrations.AddField(
            model_name='cleanerstore',
            name='role',
            field=models.CharField(choices=[('dmm', 'ДММ'), ('tmm', 'ТММ'), ('ts', 'ТС — технический сотрудник/уборщик'), ('janitor', 'Дворник')], default='ts', max_length=12, verbose_name='Роль'),
        ),
        migrations.AddField(
            model_name='store',
            name='cleaning_mode',
            field=models.TextField(blank=True, verbose_name='Режим уборки'),
        ),
        migrations.AddField(
            model_name='store',
            name='review_notes',
            field=models.TextField(blank=True, verbose_name='Требует проверки'),
        ),
        migrations.AddField(
            model_name='store',
            name='source_fot',
            field=models.TextField(blank=True, verbose_name='Исходное значение ФОТ из Excel'),
        ),
        migrations.AddField(
            model_name='store',
            name='source_number',
            field=models.CharField(blank=True, max_length=40, verbose_name='Номер в источнике'),
        ),
        migrations.AlterField(
            model_name='cleaner',
            name='last_name',
            field=models.CharField(blank=True, max_length=100, verbose_name='Фамилия'),
        ),
        migrations.AlterField(
            model_name='cleanerstore',
            name='cleaner',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='store_links', to='crm.cleaner', verbose_name='Сотрудник'),
        ),
        migrations.AlterField(
            model_name='store',
            name='address',
            field=models.CharField(blank=True, max_length=255, verbose_name='Адрес'),
        ),
        migrations.AddConstraint(
            model_name='cleanerstore',
            constraint=models.UniqueConstraint(fields=('cleaner', 'store', 'role'), name='unique_person_store_role'),
        ),
        migrations.AddField(
            model_name='registryimport',
            name='created_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL, verbose_name='Администратор'),
        ),
        migrations.AddField(
            model_name='registrysource',
            name='link',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='crm.cleanerstore', verbose_name='Привязка'),
        ),
        migrations.AddField(
            model_name='registrysource',
            name='store',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='crm.store', verbose_name='Магазин'),
        ),
    ]
