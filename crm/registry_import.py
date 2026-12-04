"""Предварительный просмотр и подтверждаемое применение реестра."""

import hashlib
import json
from difflib import SequenceMatcher

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .import_parser import normalized, phone_key
from .models import City, Cleaner, CleanerStore, RegistryImport, RegistrySource, Store
from .known_coordinates import apply_known_coordinates


def build_preview(batch, data=None):
    sources = {item.key: item for item in RegistrySource.objects.select_related("store", "link")}
    stores = list(Store.objects.select_related("city"))
    people = list(Cleaner.objects.all())
    form = forms.Form(data=data)
    groups, earlier, signature = [], [], []
    counts = {"stores": 0, "people": 0, "vacancies": 0, "known": 0, "review": 0}
    for file in batch.data["files"]:
        for source_store in file["stores"]:
            item = dict(source_store, location=file["location"], people=[])
            item["field"] = f"store_{len(groups)}"
            binding = sources.get(item["key"])
            candidates = [s for s in stores if s.city.name == file["location"] and any(
                source and target and (source == target or SequenceMatcher(None, source, target).ratio() >= 0.9)
                for source, target in ((normalized(item["number"]), normalized(s.source_number)),
                                       (normalized(item["name"]), normalized(s.name)),
                                       (normalized(item["address"]), normalized(s.address))))]
            if binding:
                choices, initial = [("keep", "Уже импортирован — сохранить текущие данные")], "keep"
                item["existing"] = binding.store
                counts["known"] += 1
            else:
                choices = [("skip", "Пропустить магазин и его сотрудников"), ("new", "Создать магазин")]
                choices += [(f"store:{s.pk}", f"Связать с существующим: {s}") for s in candidates]
                initial = f"store:{candidates[0].pk}" if len(candidates) == 1 else "new"
                counts["stores"] += initial == "new"
            item["candidates"] = bool(candidates) and not binding
            form.fields[item["field"]] = forms.ChoiceField(label="Действие с магазином", choices=choices, initial=initial)
            signature.append((item["key"], choices))
            for source_person in source_store["people"]:
                person = dict(source_person)
                person["field"] = f"person_{len(groups)}_{len(item['people'])}"
                known = sources.get(person["key"])
                matches = [p for p in people if person["name"] and (
                    (phone_key(person["phone"]) and phone_key(p.phone) == phone_key(person["phone"])) or
                    (normalized(str(p)) and (normalized(str(p)) == normalized(person["name"]) or
                     SequenceMatcher(None, normalized(str(p)), normalized(person["name"])).ratio() >= 0.88)))]
                previous = [p for p in earlier if person["name"] and p["name"] and (
                    (phone_key(person["phone"]) and phone_key(p["phone"]) == phone_key(person["phone"])) or
                    (normalized(p["name"]) == normalized(person["name"]) or
                     SequenceMatcher(None, normalized(p["name"]), normalized(person["name"])).ratio() >= 0.88))]
                if known:
                    choices, initial = [("keep", "Уже импортирован — сохранить ручные изменения")], "keep"
                    counts["known"] += 1
                elif person["name"]:
                    choices = [("skip", "Пропустить запись"), ("new", "Создать отдельного человека")]
                    choices += [(f"person:{p.pk}", f"Связать с сотрудником: {p} · {p.phone or 'телефон не указан'}") for p in matches]
                    choices += [(f"row:{p['key']}", f"Тот же человек, что в Excel: {p['location']}, строка {p['row']}") for p in previous]
                    source_phone = phone_key(person["phone"])
                    exact_phone_matches = [p for p in matches if source_phone and phone_key(p.phone) == source_phone]
                    exact_previous_phone = [p for p in previous if source_phone and phone_key(p["phone"]) == source_phone]
                    exact_name_matches = [p for p in matches if not source_phone and normalized(str(p)) == normalized(person["name"])]
                    exact_previous_name = [p for p in previous if not source_phone and normalized(p["name"]) == normalized(person["name"])]
                    if len(exact_phone_matches) == 1:
                        initial = f"person:{exact_phone_matches[0].pk}"
                    elif exact_previous_phone:
                        initial = f"row:{exact_previous_phone[0]['key']}"
                    elif len(exact_name_matches) == 1:
                        initial = f"person:{exact_name_matches[0].pk}"
                    elif len(exact_previous_name) == 1:
                        initial = f"row:{exact_previous_name[0]['key']}"
                    else:
                        initial = "new"
                    counts["people"] += initial == "new" and form.fields[item["field"]].initial != "skip"
                else:
                    choices = [("skip", "Пропустить запись"), ("vacancy", "Сохранить незаполненную позицию и примечания")]
                    initial = "vacancy"
                    counts["vacancies"] += form.fields[item["field"]].initial != "skip"
                person["candidates"] = bool(matches or previous) and not known
                person["role_label"] = CleanerStore.Role(person["role"]).label
                person["employment_label"] = CleanerStore.Employment(person["employment"]).label
                form.fields[person["field"]] = forms.ChoiceField(label="Действие с сотрудником", choices=choices, initial=initial)
                signature.append((person["key"], choices))
                if person["review"] or person["candidates"]:
                    counts["review"] += 1
                earlier.append(dict(person, location=file["location"]))
                item["people"].append(person)
            if item["review"] or item["candidates"]:
                counts["review"] += 1
            groups.append(item)
    token = hashlib.sha256(json.dumps(signature, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    form.fields["preview_token"] = forms.CharField(widget=forms.HiddenInput, initial=token)
    form.fields["confirm"] = forms.BooleanField(label="Подтверждаю выбранные действия. Совпадения и неполные записи проверены.")
    for group in groups:
        group["control"] = form[group["field"]]
        for person in group["people"]:
            person["control"] = form[person["field"]]
    return {"groups": groups, "form": form, "counts": counts, "token": token}


@transaction.atomic
def apply_import(batch_id, user, data):
    batch = RegistryImport.objects.select_for_update().get(pk=batch_id, created_by=user)
    if batch.applied_at:
        return batch.result
    locations = [file["location"] for file in batch.data["files"]]
    cities = {city.name: city for city in City.objects.select_for_update().filter(name__in=locations).order_by("pk")}
    if any(location not in cities for location in locations):
        raise ValidationError("Локация отсутствует в справочнике. Восстановите Кемерово и Томск перед импортом.")
    preview = build_preview(batch, data)
    if not preview["form"].is_valid():
        raise ValidationError("Проверьте выбранные действия и подтвердите импорт.")
    selected = preview["form"].cleaned_data
    if selected["preview_token"] != preview["token"]:
        raise ValidationError("Реестр изменился после предварительного просмотра. Проверьте обновлённые варианты и повторите подтверждение.")
    result = {"stores": 0, "people": 0, "links": 0, "skipped": 0}
    resolved = {}
    for group in preview["groups"]:
        action = selected[group["field"]]
        if action == "skip":
            result["skipped"] += 1 + len(group["people"])
            continue
        if action == "keep":
            store = RegistrySource.objects.get(key=group["key"]).store
        elif action.startswith("store:"):
            store = Store.objects.get(pk=action.split(":")[1], city=cities[group["location"]])
        else:
            store = Store(city=cities[group["location"]], name=group["name"], address=group["address"],
                          source_number=group["number"], cleaning_mode=group["cleaning_mode"],
                          source_fot=group["source_fot"], note=group["note"], review_notes="\n".join(group["review"]))
            apply_known_coordinates(store)
            store.full_clean()
            store.save()
            result["stores"] += 1
        apply_known_coordinates(store)
        RegistrySource.objects.update_or_create(
            key=group["key"],
            defaults={"store": store, "link": None, "sheet_name": group["sheet"],
                      "row_number": group["row"], "snapshot": group["raw"]},
        )
        for person in group["people"]:
            action = selected[person["field"]]
            if action == "skip":
                result["skipped"] += 1
                continue
            if person["role"] == CleanerStore.Role.JANITOR:
                Store.objects.filter(pk=store.pk).update(needs_janitor=True)
            if action == "keep":
                previous = RegistrySource.objects.get(key=person["key"])
                if previous.link_id:
                    resolved[person["key"]] = previous.link.cleaner
                previous.store = store
                previous.sheet_name = person["sheet"]
                previous.row_number = person["row"]
                previous.snapshot = person["raw"]
                previous.save(update_fields=["store", "sheet_name", "row_number", "snapshot"])
                continue
            cleaner = None
            if action == "new":
                cleaner = Cleaner(display_name=person["name"], phone=person["phone"], is_cleaner=person["role"] == CleanerStore.Role.TS)
                cleaner.full_clean()
                cleaner.save()
                result["people"] += 1
            elif action.startswith("person:"):
                cleaner = Cleaner.objects.select_for_update().get(pk=action.split(":")[1])
            elif action.startswith("row:"):
                cleaner = resolved.get(action.split(":")[1])
                if cleaner is None:
                    raise ValidationError("Ссылка на другую строку Excel ведёт к пропущенной или незаполненной позиции. Выберите сотрудника либо пропустите запись.")
            if cleaner and cleaner.status != Cleaner.Status.ACTIVE:
                cleaner.status = Cleaner.Status.ACTIVE
                cleaner.save(update_fields=["status"])
            if cleaner and person["role"] == CleanerStore.Role.TS and not cleaner.is_cleaner:
                cleaner.is_cleaner = True
                cleaner.save(update_fields=["is_cleaner"])
            defaults = {"employment": person["employment"], "individual_schedule": person["individual_schedule"],
                        "note": person["note"], "review_notes": "\n".join(person["review"])}
            if cleaner:
                link, created = CleanerStore.objects.get_or_create(store=store, cleaner=cleaner, role=person["role"], defaults=defaults)
                if not link.is_active:
                    link.is_active = True
                    link.end_date = None
                    link.full_clean()
                    link.save(update_fields=["is_active", "end_date"])
                    created = True
            else:
                link = CleanerStore.objects.create(store=store, role=person["role"], **defaults)
                created = True
            RegistrySource.objects.update_or_create(
                key=person["key"],
                defaults={"store": store, "link": link, "sheet_name": person["sheet"],
                          "row_number": person["row"], "snapshot": person["raw"]},
            )
            resolved[person["key"]] = cleaner
            result["links"] += created
    from .workbook_sync import sync_cities_to_workbooks
    sync_cities_to_workbooks([cities[location].pk for location in locations])
    batch.applied_at = timezone.now()
    batch.result = result
    batch.save(update_fields=["applied_at", "result"])
    return result
