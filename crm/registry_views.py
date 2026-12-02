from functools import wraps
from decimal import Decimal, InvalidOperation

from django.conf import settings as django_settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .import_parser import normalized, parse_workbook
from .models import AppSetting, Cleaner, CleanerStore, City, RegistryImport, Store
from .registry_forms import RegistryLinkForm, RegistryUploadForm
from .registry_import import apply_import, build_preview
from .views import current_city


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
    "store": (Store, ("name", "source_number", "address", "cleaning_mode", "source_fot", "note")),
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


@registry_access
def registry(request):
    city = current_city(request)
    if city is None:
        city = City.objects.filter(is_active=True).order_by("name").first()
        if city:
            request.session["city_id"] = str(city.pk)
    stores = Store.objects.filter(city=city, status=Store.Status.ACTIVE).order_by(Lower("name"), Lower("address"), "pk")
    query = request.GET.get("q", "").strip()
    if query:
        stores = stores.filter(Q(name__icontains=query) | Q(address__icontains=query) | Q(source_number__icontains=query))
    selected = request.GET.get("store", "")
    store = get_object_or_404(Store, pk=selected, city=city, status=Store.Status.ACTIVE) if selected.isdigit() else None
    rows, missing_roles = [], []
    if store:
        role_order = {role: index for index, (role, _) in enumerate(CleanerStore.Role.choices)}
        links = sorted(store.cleaner_links.filter(is_active=True).select_related("cleaner"), key=lambda link: (role_order[link.role], link.pk))
        present = set()
        for link in links:
            present.add(link.role)
            rows.append({"link": link, "person_cells": cells(link.cleaner, "person", ("display_name", "phone", "status")) if link.cleaner_id else [],
                         "link_cells": cells(link, "link", ("role", "employment", "individual_schedule", "note"))})
        missing_roles = [label for value, label in CleanerStore.Role.choices if value not in present]
    points = [{"id": item.pk, "name": item.name or item.source_number or "Магазин", "address": item.address,
               "city": item.city.name, "city_id": item.city_id,
               "lat": float(item.latitude) if item.latitude is not None else None,
               "lon": float(item.longitude) if item.longitude is not None else None} for item in stores]
    setting = AppSetting.objects.filter(pk=1).first()
    api_key = (setting.yandex_maps_api_key if setting else "") or django_settings.YANDEX_MAPS_API_KEY
    center = [56.4846, 84.9476] if city and city.name == "Томск" else [55.3547, 86.0873]
    return render(request, "crm/registry.html", {"city": city, "query": query, "stores": stores, "store": store,
                  "store_cells": cells(store, "store", EDITABLE["store"][1]) if store else [], "rows": rows,
                  "missing_roles": missing_roles, "points": points, "api_key": api_key, "map_center": center})


@registry_access
@require_POST
def save_geocoded_coordinates(request, pk):
    try:
        latitude = Decimal(request.POST.get("latitude", ""))
        longitude = Decimal(request.POST.get("longitude", ""))
    except InvalidOperation:
        return JsonResponse({"error": "Карта вернула некорректные координаты."}, status=400)
    if not latitude.is_finite() or not longitude.is_finite() or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return JsonResponse({"error": "Координаты находятся вне допустимого диапазона."}, status=400)
    with transaction.atomic():
        store = get_object_or_404(Store.objects.select_for_update(), pk=pk, status=Store.Status.ACTIVE)
        if normalized(request.POST.get("address", "")) != normalized(store.address):
            return JsonResponse({"error": "Адрес магазина уже изменился."}, status=409)
        if store.has_coordinates:
            return JsonResponse({"saved": False, "message": "Координаты уже заданы вручную."}, status=409)
        store.latitude = latitude.quantize(Decimal("0.000001"))
        store.longitude = longitude.quantize(Decimal("0.000001"))
        store.save(update_fields=["latitude", "longitude"])
    return JsonResponse({"saved": True})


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
    form = RegistryLinkForm(request.POST or None, instance=slot)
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
                if form.cleaned_data["new_name"]:
                    person = Cleaner(display_name=form.cleaned_data["new_name"], phone=form.cleaned_data["new_phone"], is_cleaner=link.role == CleanerStore.Role.TS)
                    person.full_clean()
                    person.save()
                    link.cleaner = person
                existing = CleanerStore.objects.filter(store=store, cleaner=link.cleaner, role=link.role).exclude(pk=link.pk).first() if link.cleaner_id else None
                if existing and existing.is_active:
                    raise ValidationError("Этот сотрудник уже назначен на такую роль в магазине.")
                if existing:
                    existing.is_active, existing.end_date = True, None
                    existing.full_clean()
                    existing.save(update_fields=["is_active", "end_date"])
                    if existing.role == CleanerStore.Role.TS and existing.cleaner_id:
                        Cleaner.objects.filter(pk=existing.cleaner_id).update(is_cleaner=True)
                    messages.success(request, "Ранее снятая привязка восстановлена с сохранением истории.")
                    return redirect(f"{reverse('registry')}?city={store.city_id}&store={store.pk}")
                link.full_clean()
                link.save()
                if link.cleaner_id and link.role == CleanerStore.Role.TS:
                    Cleaner.objects.filter(pk=link.cleaner_id).update(is_cleaner=True)
            messages.success(request, "Привязка сотрудника сохранена.")
            return redirect(f"{reverse('registry')}?city={store.city_id}&store={store.pk}")
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "Такая привязка уже существует. Обновите карточку магазина.")
    return render(request, "crm/form.html", {"form": form, "title": "Назначить сотрудника", "help_text": "Выберите существующего человека, укажите нового или оставьте позицию незаполненной."})


@registry_access
@require_POST
def detach_link(request, pk):
    with transaction.atomic():
        link = get_object_or_404(CleanerStore.objects.select_for_update(), pk=pk)
        link.is_active = False
        link.end_date = timezone.localdate()
        link.save(update_fields=["is_active", "end_date"])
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
