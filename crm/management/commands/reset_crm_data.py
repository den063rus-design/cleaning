import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from crm.models import Cleaner, CleanerStore, RegistryImport, RegistrySource, ScheduleEntry, Store


class Command(BaseCommand):
    help = "Сохраняет гео-точки и очищает магазины, сотрудников, расписание и историю импорта."

    def add_arguments(self, parser):
        parser.add_argument("--coordinates-file", required=True, help="Файл для резервной копии координат магазинов.")
        parser.add_argument("--confirm", action="store_true", help="Подтвердить очистку рабочих данных CRM.")
        parser.add_argument("--dry-run", action="store_true", help="Показать объём очистки без изменений.")

    def handle(self, *args, **options):
        if not options["dry_run"] and not options["confirm"]:
            raise CommandError("Для очистки данных укажите --confirm. Сначала выполните проверку с --dry-run.")

        counts = {
            "магазинов": Store.objects.count(),
            "сотрудников": Cleaner.objects.count(),
            "привязок": CleanerStore.objects.count(),
            "назначений расписания": ScheduleEntry.objects.count(),
            "связей со строками Excel": RegistrySource.objects.count(),
            "импортов": RegistryImport.objects.count(),
        }
        coordinate_count = Store.objects.filter(
            Q(latitude__isnull=False) | Q(longitude__isnull=False)
        ).count()
        self.stdout.write("Будет сохранено гео-точек: {}".format(coordinate_count))
        for label, count in counts.items():
            self.stdout.write("Будет удалено, {}: {}".format(label, count))
        self.stdout.write("Города, учётные записи и ключи настроек останутся.")
        if options["dry_run"]:
            return

        backup_path = Path(options["coordinates_file"]).expanduser()
        if backup_path.exists():
            raise CommandError("Файл резервной копии уже существует: {}. Укажите новый путь.".format(backup_path))
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        coordinates = [
            {
                "city": store.city.name,
                "source_number": store.source_number,
                "name": store.name,
                "address": store.address,
                "latitude": str(store.latitude) if store.latitude is not None else None,
                "longitude": str(store.longitude) if store.longitude is not None else None,
            }
            for store in Store.objects.select_related("city").filter(
                Q(latitude__isnull=False) | Q(longitude__isnull=False)
            )
        ]
        backup_path.write_text(
            json.dumps(coordinates, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        backup_path.chmod(0o600)

        with transaction.atomic():
            ScheduleEntry.objects.all().delete()
            RegistrySource.objects.all().delete()
            RegistryImport.objects.all().delete()
            CleanerStore.objects.all().delete()
            Cleaner.objects.all().delete()
            Store.objects.all().delete()

        self.stdout.write(self.style.SUCCESS("Рабочие данные очищены."))
        self.stdout.write("Копия координат сохранена: {}".format(backup_path))
