import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from crm.models import Store


class Command(BaseCommand):
    help = "Восстанавливает координаты магазинов из резервной копии по городу и номеру источника."

    def add_arguments(self, parser):
        parser.add_argument("coordinates_file", help="Путь к резервной копии координат.")

    def handle(self, *args, **options):
        backup_path = Path(options["coordinates_file"]).expanduser()
        try:
            coordinates = json.loads(backup_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError("Не удалось прочитать резервную копию координат.") from exc
        if not isinstance(coordinates, list):
            raise CommandError("Формат резервной копии не распознан.")

        restored = 0
        unmatched = []
        ambiguous = []
        for item in coordinates:
            city_name = str(item.get("city") or "").strip()
            source_number = str(item.get("source_number") or "").strip()
            name = str(item.get("name") or "").strip()
            address = str(item.get("address") or "").strip()
            matches = Store.objects.filter(city__name=city_name)
            if source_number:
                numbered = list(matches.filter(source_number=source_number)[:2])
                if len(numbered) == 1:
                    store = numbered[0]
                else:
                    store = None
            else:
                store = None

            if store is None and (name or address):
                criteria = {}
                if name:
                    criteria["name"] = name
                if address:
                    criteria["address"] = address
                matches = list(Store.objects.filter(city__name=city_name, **criteria)[:2])
                if len(matches) == 1:
                    store = matches[0]
                elif len(matches) > 1:
                    ambiguous.append(item)
                    continue

            if store is None:
                unmatched.append(item)
                continue

            updates = {}
            if item.get("latitude") is not None:
                try:
                    updates["latitude"] = Decimal(item["latitude"])
                except (InvalidOperation, TypeError):
                    raise CommandError("В копии обнаружено некорректное значение широты.")
            if item.get("longitude") is not None:
                try:
                    updates["longitude"] = Decimal(item["longitude"])
                except (InvalidOperation, TypeError):
                    raise CommandError("В копии обнаружено некорректное значение долготы.")
            if updates:
                Store.objects.filter(pk=store.pk).update(**updates)
                restored += 1

        self.stdout.write(self.style.SUCCESS("Восстановлено магазинов с координатами: {}".format(restored)))
        self.stdout.write("Не найдено совпадение: {}".format(len(unmatched)))
        self.stdout.write("Найдено неоднозначных совпадений: {}".format(len(ambiguous)))
        for item in unmatched + ambiguous:
            self.stdout.write("{} · {} · {}".format(item.get("city", ""), item.get("name", ""), item.get("address", "")))
