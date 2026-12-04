from functools import wraps
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings as django_settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
from django.http import FileResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .import_parser import parse_workbook
from .known_coordinates import coordinates_for
from .models import AppSetting, Cleaner, CleanerStore, City, RegistryImport, Store
from .registry_forms import RegistryLinkForm, RegistryUploadForm
from .registry_import import apply_import, build_preview
from .views import current_city
from .registry_export import build_registry_workbook
from .workbook_sync import sync_object_to_workbooks


def registry_access(view):
    @wraps(view)
    @login_required
    @never_cache
    def wrapped(request, *args, **kwargs):
        if not (request.user.is_staff or request.user.is_superuser):
            return HttpResponseForbidden("Реестр доступен только администратору.")
        return view(request, *args, **kwargs)
    return wrapped


EDITABLE = {
    "store": (Store, ("name", "address", "cleaning_mode", "source_fot", "note")),
    "person": (Cleaner, ("display_name", "phone", "status")),
    "link": (CleanerStore, ("role", "employment", "individual_schedule", "note")),
}


def cells(obj, kind, names):
    result = []
    for name in names:
        field = obj._meta.get_field(name)
        value = getattr(obj, name)
        display = dict(field.choices).get(value, value) if field.choices else value
        if kind == "person" and name == "display_name":
            display = str(obj)
        result.append({"label": field.verbose_name, "field": name, "raw": value, "display": display,
                       "input_value": display if name == "display_name" else value, "choices": field.choices,
                       "multiline": field.get_internal_type() == "TextField", "max_length": field.max_length,
                       "url": reverse("registry_update", args=[kind, obj.pk])})
    return result


def registry_map_points(stores):
    points = []
    for item in stores:
        if item.latitude is None and item.longitude is None:
            coordinates = coordinates_for(item.city.name, item.source_number, item.name)
            if coordinates:
                item.latitude, item.longitude = coordinates
        points.append({
            "id": item.pk,
            "name": item.name or "Магазин",
            "address": item.address,
            "city": item.city.name,
            "city_id": item.city_id,
            "lat": float(item.latitude) if item.latitude is not None else None,
            "lon": float(item.longitude) if item.longitude is not None else None,
        })
    return points


@registry_access
def registry(request):
    city = current_city(request)
    if city is None:
        city = City.objects.filter(is_active=True).order_by("name").first()
        if city:
            request.session["city_id"] = str(city.pk)
    stores = Store.objects.select_related("city").filter(city=city, status=Store.Status.ACTIVE).order_by(Lower("name"), Lower("address"), "pk")
    map_store_id = request.GET.get("map_store", "")
    map_store = get_object_or_404(Store.objects.select_related("city"), pk=map_store_id, city=city, status=Store.Status.ACTIVE) if map_store_id.isdigit() else None
    selected = request.GET.get("store", "")
    store = get_object_or_404(Store.objects.select_related("city"), pk=selected, city=city, status=Store.Status.ACTIVE) if selected.isdigit() else None
    if store and store.latitude is None and store.longitude is None:
        coordinates = coordinates_for(store.city.name, store.source_number, store.name)
        if coordinates:
            store.latitude, store.longitude = coordinates
    store_rows = list(stores)
    rows, missing_roles, role_groups = [], [], []
    if store:
        role_order = {role: index for index, (role, _) in enumerate(CleanerStore.Role.choices)}
        links = sorted(
            store.cleaner_links.filter(
                is_active=True,
                cleaner__isnull=False,
                cleaner__status=Cleaner.Status.ACTIVE,
            ).select_related("cleaner"),
            key=lambda link: (role_order.get(link.role, len(role_order)), link.pk),
        )
        for link in links:
            rows.append({"link": link, "person_cells": cells(link.cleaner, "person", ("display_name", "phone", "status")) if link.cleaner_id else [],
                         "link_cells": cells(link, "link", ("role", "employment", "individual_schedule", "note"))})
        for value, label in CleanerStore.Role.choices:
            group_rows = [row for row in rows if row["link"].role == value]
            required = value == CleanerStore.Role.TS or (value == CleanerStore.Role.JANITOR and store.needs_janitor)
            if group_rows or required:
                role_groups.append({"value": value, "label": label, "rows": group_rows})
                if not group_rows:
                    missing_roles.append(label)
    points = registry_map_points(store_rows)
    setting = AppSetting.objects.filter(pk=1).first()
    api_key = (setting.yandex_maps_api_key if setting else "") or django_settings.YANDEX_MAPS_API_KEY
    center = [56.4846, 84.9476] if city and city.name == "Томск" else [55.3547, 86.0873]
    picker_store = map_store or store
    selected_map_store_id = str(picker_store.pk) if picker_store else ""
    return render(request, "crm/registry.html", {"city": city, "registry_stores": store_rows,
                  "selected_map_store_id": selected_map_store_id, "picker_store": picker_store,
                  "map_store": map_store, "store": store,
                  "store_cells": cells(store, "store", EDITABLE["store"][1]) if store else [], "rows": rows,
                  "role_groups": role_groups, "missing_roles": missing_roles, "points": points,
                  "api_key": api_key, "map_center": center})


@registry_access
@require_GET
def map_data(request):
    city = current_city(request)
    if city is None:
        city = City.objects.filter(is_active=True).order_by("name").first()
        if city:
            request.session["city_id"] = str(city.pk)
    if city is None:
        return JsonResponse({"error": "Нет доступных городов."}, status=404)
    stores = list(
        Store.objects.select_related("city")
        .filter(city=city, status=Store.Status.ACTIVE)
        .order_by(Lower("name"), Lower("address"), "pk")
    )
    center = [56.4846, 84.9476] if city.name == "Томск" else [55.3547, 86.0873]
    return JsonResponse({"city": {"id": city.pk, "name": city.name}, "center": center,
                         "points": registry_map_points(stores)})


@registry_access
@require_GET
def geocode_address(request):
    query = request.GET.get("q", "").strip()
    if not query:
        return JsonResponse({"error": "Введите адрес для поиска."}, status=400)
    if len(query) > 255:
        return JsonResponse({"error": "Адрес слишком длинный."}, status=400)

    city = current_city(request)
    if city and city.name.casefold() not in query.casefold():
        query = f"{query}, {city.name}"

    setting = AppSetting.objects.filter(pk=1).first()
    api_key = (setting.yandex_maps_api_key if setting else "") or django_settings.YANDEX_MAPS_API_KEY
    if not api_key:
        return JsonResponse({"error": "В настройках CRM не указан ключ Яндекс.Карт."}, status=503)

    params = urlencode({"apikey": api_key, "geocode": query, "lang": "ru_RU", "format": "json", "results": 1})
    geocoder_request = Request(
        f"https://geocode-maps.yandex.ru/v1/?{params}",
        headers={"Referer": request.build_absolute_uri("/")},
    )
    try:
        with urlopen(geocoder_request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 403:
            message = "Яндекс отклонил запрос Геокодера (403). Проверьте привязку ключа и разрешённый домен."
        elif exc.code == 429:
            message = "Превышен лимит запросов к Геокодеру Яндекса. Попробуйте позже."
        else:
            message = f"Геокодер Яндекса вернул ошибку {exc.code}."
        return JsonResponse({"error": message}, status=502)
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Сервер CRM не смог получить ответ от Геокодера Яндекса."}, status=502)

    members = payload.get("response", {}).get("GeoObjectCollection", {}).get("featureMember", [])
    if not members:
        return JsonResponse({"error": "Адрес не найден. Уточните адрес или добавьте город."}, status=404)

    geo_object = members[0].get("GeoObject", {})
    position = geo_object.get("Point", {}).get("pos", "").split()
    if len(position) != 2:
        return JsonResponse({"error": "Яндекс не вернул координаты для найденного адреса."}, status=502)

    metadata = geo_object.get("metaDataProperty", {}).get("GeocoderMetaData", {})
    return JsonResponse({
        "latitude": float(position[1]),
        "longitude": float(position[0]),
        "address": metadata.get("text") or geo_object.get("name") or query,
    })


@registry_access
@require_POST
def update_cell(request, kind, pk):
    if kind not in EDITABLE or request.POST.get("field") not in EDITABLE[kind][1]:
        return JsonResponse({"error": "Это поле нельзя изменить в таблице."}, status=400)
    model, _ = EDITABLE[kind]
    name = request.POST["field"]
    try:
        with transaction.atomic():
            obj = get_object_or_404(model.objects.select_for_update(), pk=pk)
            original = str(getattr(obj, name)).replace("\r\n", "\n")
            if "original" not in request.POST or original != request.POST["original"].replace("\r\n", "\n"):
                return JsonResponse({"error": "Данные уже изменились. Обновите страницу перед редактированием."}, status=409)
            value = request.POST.get("value", "")
            if len(value) > 10000:
                raise ValidationError("Слишком длинное значение.")
            setattr(obj, name, model._meta.get_field(name).clean(value, obj))
            if isinstance(obj, Store) and not obj.name.strip() and not obj.address.strip():
                raise ValidationError("У магазина должно быть название или адрес.")
            obj.full_clean()
            obj.save(update_fields=[name])
            sync_object_to_workbooks(obj)
            if isinstance(obj, CleanerStore) and obj.role == CleanerStore.Role.JANITOR:
                Store.objects.filter(pk=obj.store_id).update(needs_janitor=True)
            if isinstance(obj, CleanerStore) and obj.cleaner_id and obj.role == CleanerStore.Role.TS:
                Cleaner.objects.filter(pk=obj.cleaner_id).update(is_cleaner=True)
            display = cells(obj, kind, [name])[0]["display"]
            return JsonResponse({"value": getattr(obj, name), "display": display, "message": "Сохранено"})
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "У этого человека уже есть такая роль в магазине."}, status=400)


@registry_access
def add_link(request, pk):
    store = get_object_or_404(Store, pk=pk)
    slot_id = request.GET.get("slot", "")
    slot = get_object_or_404(CleanerStore, pk=slot_id, store=store, cleaner__isnull=True, is_active=True) if slot_id.isdigit() else None
    requested_role = request.GET.get("role", "")
    initial = {"role": requested_role} if not slot and requested_role in dict(CleanerStore.Role.choices) else {}
    form = RegistryLinkForm(request.POST or None, instance=slot, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                Store.objects.select_for_update().get(pk=store.pk)
                if slot:
                    current = CleanerStore.objects.select_for_update().get(pk=slot.pk)
                    if current.cleaner_id or not current.is_active:
                        raise ValidationError("Эту позицию уже изменили. Обновите карточку магазина.")
                link = form.save(commit=False)
                link.store = store
                existing = CleanerStore.objects.filter(store=store, cleaner=link.cleaner, role=link.role).exclude(pk=link.pk).first() if link.cleaner_id else None
                if existing and existing.is_active:
                    raise ValidationError("Этот сотрудник уже назначен на такую роль в магазине.")
                if existing:
                    existing.is_active, existing.end_date = True, None
                    existing.full_clean()
                    existing.save(update_fields=["is_active", "end_date"])
                    if existing.role == CleanerStore.Role.JANITOR:
                        Store.objects.filter(pk=store.pk).update(needs_janitor=True)
                    if existing.role == CleanerStore.Role.TS and existing.cleaner_id:
                        Cleaner.objects.filter(pk=existing.cleaner_id).update(is_cleaner=True)
                    sync_object_to_workbooks(existing)
                    messages.success(request, "Ранее снятая привязка восстановлена с сохранением истории.")
                    return redirect(f"{reverse('registry')}?city={store.city_id}&store={store.pk}")
                link.full_clean()
                link.save()
                if link.role == CleanerStore.Role.JANITOR:
                    Store.objects.filter(pk=store.pk).update(needs_janitor=True)
                if link.cleaner_id and link.role == CleanerStore.Role.TS:
                    Cleaner.objects.filter(pk=link.cleaner_id).update(is_cleaner=True)
                sync_object_to_workbooks(link)
            messages.success(request, "Привязка сотрудника сохранена.")
            return redirect(f"{reverse('registry')}?city={store.city_id}&store={store.pk}")
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "Такая привязка уже существует. Обновите карточку магазина.")
    return render(request, "crm/form.html", {"form": form, "title": "Назначить сотрудника", "help_text": "Выберите сотрудника из раздела «ТС»."})


@registry_access
@require_POST
def detach_link(request, pk):
    with transaction.atomic():
        link = get_object_or_404(CleanerStore.objects.select_for_update(), pk=pk)
        link.is_active = False
        link.end_date = timezone.localdate()
        link.save(update_fields=["is_active", "end_date"])
        sync_object_to_workbooks(link)
    messages.success(request, "Привязка снята. Старые назначения и отчёты сохранены.")
    return redirect(f"{reverse('registry')}?city={link.store.city_id}&store={link.store_id}")


@registry_access
def import_upload(request):
    form = RegistryUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        parsed = []
        try:
            for field, location in (("kemerovo", "Кемерово"), ("tomsk", "Томск")):
                file = form.cleaned_data.get(field)
                if file:
                    parsed.append(parse_workbook(file.read(), location))
        except Exception:
            form.add_error(None, "Не удалось разобрать Excel. Проверьте формат .xlsx, заголовки и допустимый размер листа (5000 строк, 32 столбца).")
        else:
            batch = RegistryImport.objects.create(created_by=request.user, data={"files": parsed})
            return redirect("registry_import_preview", pk=batch.pk)
    return render(request, "crm/registry_upload.html", {"form": form})


@registry_access
def import_preview(request, pk):
    batch = get_object_or_404(RegistryImport, pk=pk, created_by=request.user)
    if request.method == "POST":
        try:
            apply_import(batch.pk, request.user, request.POST)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        except IntegrityError:
            messages.error(request, "Данные изменились одновременно с импортом. Проверьте предварительный просмотр ещё раз.")
        return redirect("registry_import_preview", pk=batch.pk)
    context = {"batch": batch}
    if not batch.applied_at:
        context.update(build_preview(batch))
    return render(request, "crm/registry_import.html", context)


@registry_access
def export_registry(request, city_id):
    city = get_object_or_404(City, pk=city_id, is_active=True)
    workbook = build_registry_workbook(city)
    filename = f"{city.name} Клининг.xlsx"
    return FileResponse(
        workbook,
        as_attachment=True,
        filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
