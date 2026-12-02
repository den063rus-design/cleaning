# Изменена краткая подпись роли технического сотрудника.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0002_registry'),
    ]

    operations = [
        migrations.AlterField(
            model_name='cleanerstore',
            name='role',
            field=models.CharField(choices=[('dmm', 'ДММ'), ('tmm', 'ТММ'), ('ts', 'ТС'), ('janitor', 'Дворник')], default='ts', max_length=12, verbose_name='Роль'),
        ),
    ]
