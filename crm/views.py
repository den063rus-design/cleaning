import calendar
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .forms import AppSettingForm, CleanerForm, ScheduleForm, StoreForm
from .models import AppSetting, Cleaner, CleanerStore, City, RegistryWorkbook, ScheduleEntry, Store
from .workbook_sync import sync_cities_to_workbooks, sync_object_to_workbooks

RU_DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def current_city(request):
    if request.GET.get("city") == "all":
        request.session.pop("city_id", None)
        return None
    city_id = request.GET.get("city") or request.session.get("city_id")
    if city_id and str(city_id).isdigit():
        city = City.objects.filter(pk=city_id, is_active=True).first()
        if city:
            request.session["city_id"] = str(city.pk)
            return city
    return None


@login_required
def home(request):
    if request.user.is_staff or request.user.is_superuser:
        return redirect("registry")
    return redirect("schedule")


def month_value(request):
    raw = request.GET.get("month") or timezone.localdate().strftime("%Y-%m")
    try:
        year, month = map(int, raw.split("-"))
        if 1 <= month <= 12 and 2000 <= year <= 2100:
            return year, month, raw
    except (ValueError, TypeError):
        pass
    today = timezone.localdate()
    return today.year, today.month, today.strftime("%Y-%m")


@login_required
def schedule(request):
    city = current_city(request)
    year, month, month_text = month_value(request)
    stores = Store.objects.select_related("city").filter(status=Store.Status.ACTIVE)
    entries = ScheduleEntry.objects.select_related("store__city", "cleaner").filter(date__year=year, date__month=month)
    cleaners = Cleaner.objects.filter(is_cleaner=True, status=Cleaner.Status.ACTIVE)
    if city:
        stores = stores.filter(city=city)
        entries = entries.filter(store__city=city)
        cleaners = cleaners.filter(store_links__store__city=city, store_links__store__status=Store.Status.ACTIVE, store_links__is_active=True, store_links__role=CleanerStore.Role.TS).distinct()
    store_id = request.GET.get("store", "")
    cleaner_id = request.GET.get("cleaner", "")
    if store_id.isdigit():
        entries = entries.filter(store_id=store_id)
        selected_store = stores.filter(pk=store_id).first()
        if selected_store:
            cleaners = cleaners.filter(
                store_links__store=selected_store,
                store_links__store__status=Store.Status.ACTIVE,
                store_links__is_active=True,
                store_links__role=CleanerStore.Role.TS,
            ).distinct()
    if cleaner_id.isdigit():
        entries = entries.filter(cleaner_id=cleaner_id)
    by_date = {}
    for item in entries:
        by_date.setdefault(item.date.day, []).append(item)
    days = []
    for day in range(1, calendar.monthrange(year, month)[1] + 1):
        current = date(year, month, day)
        days.append({"date": current, "weekday": RU_DAYS[current.weekday()], "weekend": current.weekday() >= 5, "entries": by_date.get(day, [])})
    return render(request, "crm/schedule.html", {"city": city, "month": month_text, "days": days, "stores": stores, "cleaners": cleaners, "selected_store": store_id, "selected_cleaner": cleaner_id})


@login_required
def store_list(request):
    city = current_city(request)
    stores = Store.objects.select_related("city")
    if city:
        stores = stores.filter(city=city)
    status = request.GET.get("status", "active")
    if status in dict(Store.Status.choices):
        stores = stores.filter(status=status)
    query = request.GET.get("q", "").strip()
    if query:
        stores = stores.filter(Q(name__icontains=query) | Q(address__icontains=query))
    stores = list(stores)
    store_ids = [store.pk for store in stores]
    assigned_roles = {}
    role_rows = CleanerStore.objects.filter(
        store_id__in=store_ids,
        is_active=True,
        cleaner__isnull=False,
        cleaner__status=Cleaner.Status.ACTIVE,
        role__in=(CleanerStore.Role.TS, CleanerStore.Role.JANITOR),
    ).values_list("store_id", "role")
    for store_id, role in role_rows:
        assigned_roles.setdefault(store_id, set()).add(role)

    for store in stores:
        roles = assigned_roles.get(store.pk, set())
        has_ts = CleanerStore.Role.TS in roles
        has_janitor = CleanerStore.Role.JANITOR in roles
        if has_ts and has_janitor:
            store.staff_presence = "green"
            store.staff_presence_label = "Назначены ТС и дворник"
        elif has_ts or has_janitor:
            store.staff_presence = "yellow"
            store.staff_presence_label = "Назначен только ТС" if has_ts else "Назначен только дворник"
        else:
            store.staff_presence = "red"
            store.staff_presence_label = "Не назначены ТС и дворник"
    return render(request, "crm/store_list.html", {"stores": stores, "query": query, "status_filter": status})


def _store_staff_cells(obj, kind, field_names):
    result = []
    for name in field_names:
        field = obj._meta.get_field(name)
        value = getattr(obj, name)
        display = dict(field.choices).get(value, value) if field.choices else value
        if kind == "person" and name == "display_name":
            display = str(obj)
        result.append({
            "label": field.verbose_name,
            "field": name,
            "raw": value,
            "display": display,
            "input_value": display if name == "display_name" else value,
            "choices": field.choices,
            "multiline": field.get_internal_type() == "TextField",
            "max_length": field.max_length,
            "url": reverse("registry_update", args=[kind, obj.pk]),
        })
    return result


@login_required
def store_staff_detail(request, pk):
    store = get_object_or_404(Store.objects.select_related("city"), pk=pk)
    store_note_cell = _store_staff_cells(store, "store", ("note",))[0]
    store_note_cell.update({"label": "Заметки", "rows": 7, "wide_editor": True, "enter_newline": True})
    role_order = {role: index for index, (role, _) in enumerate(CleanerStore.Role.choices)}
    links = list(CleanerStore.objects.filter(
        store=store,
        is_active=True,
        cleaner__isnull=False,
        cleaner__status=Cleaner.Status.ACTIVE,
    ).select_related("cleaner"))
    links.sort(key=lambda item: (role_order.get(item.role, len(role_order)), item.pk))
    rows_by_role = {role: [] for role, _ in CleanerStore.Role.choices}
    for link in links:
        rows_by_role[link.role].append({
            "link": link,
            "person_cells": _store_staff_cells(link.cleaner, "person", ("display_name", "phone")),
            "link_cells": _store_staff_cells(link, "link", ("role", "employment", "individual_schedule", "note")),
        })
    staff_groups = []
    for value, label in CleanerStore.Role.choices:
        group_rows = rows_by_role[value]
        required = value == CleanerStore.Role.TS or (value == CleanerStore.Role.JANITOR and store.needs_janitor)
        if group_rows or required:
            staff_groups.append({"value": value, "label": label, "rows": group_rows})
    return render(request, "crm/store_staff_details.html", {
        "store": store,
        "staff_groups": staff_groups,
        "store_note_cell": store_note_cell,
    })


@login_required
def store_form(request, pk=None):
    instance = get_object_or_404(Store, pk=pk) if pk else None
    form = StoreForm(request.POST or None, instance=instance)
    if form.is_valid():
        store = form.save()
        sync_object_to_workbooks(store)
        messages.success(request, "Магазин сохранён.")
        return redirect(f"/stores/?status={form.instance.status}")
    setting = AppSetting.objects.filter(pk=1).first()
    from django.conf import settings
    return render(request, "crm/form.html", {"form": form, "title": "Редактировать магазин" if instance else "Новый магазин", "map_editor": True, "map_api_key": (setting.yandex_maps_api_key if setting else "") or settings.YANDEX_MAPS_API_KEY})


@login_required
def cleaner_list(request):
    city = current_city(request)
    active_links = CleanerStore.objects.filter(is_active=True, role=CleanerStore.Role.TS, store__status=Store.Status.ACTIVE).select_related("store__city")
    cleaners = Cleaner.objects.filter(is_cleaner=True).prefetch_related(Prefetch("store_links", queryset=active_links, to_attr="active_links"))
    if city:
        cleaners = cleaners.filter(store_links__store__city=city, store_links__store__status=Store.Status.ACTIVE, store_links__is_active=True, store_links__role=CleanerStore.Role.TS).distinct()
    status = request.GET.get("status", "active")
    if status in dict(Cleaner.Status.choices):
        cleaners = cleaners.filter(status=status)
    store_id = request.GET.get("store", "")
    if store_id.isdigit():
        cleaners = cleaners.filter(store_links__store__id=store_id, store_links__store__status=Store.Status.ACTIVE, store_links__is_active=True, store_links__role=CleanerStore.Role.TS)
    query = request.GET.get("q", "").strip()
    if query:
        cleaners = cleaners.filter(Q(display_name__icontains=query) | Q(phone__icontains=query))
    stores = Store.objects.filter(status=Store.Status.ACTIVE, city=city) if city else Store.objects.filter(status=Store.Status.ACTIVE)
    return render(request, "crm/cleaner_list.html", {"cleaners": cleaners.distinct(), "stores": stores, "query": query, "status_filter": status, "selected_store": store_id})


@login_required
def cleaner_form(request, pk=None):
    instance = get_object_or_404(Cleaner, pk=pk) if pk else None
    form = CleanerForm(request.POST or None, instance=instance, city_id=current_city(request).pk if current_city(request) else None)
    if form.is_valid():
        cleaner = form.save()
        city_ids = cleaner.store_links.values_list("store__city_id", flat=True).distinct()
        sync_cities_to_workbooks(city_ids)
        messages.success(request, "Карточка ТС сохранена.")
        return redirect("cleaner_list")
    return render(request, "crm/form.html", {"form": form, "title": "Редактировать ТС" if instance else "Новый ТС"})


@login_required
def schedule_cleaners(request, store_id):
    city = current_city(request)
    stores = Store.objects.filter(status=Store.Status.ACTIVE, city__is_active=True)
    if city:
        stores = stores.filter(city=city)
    store = get_object_or_404(stores, pk=store_id)
    cleaners = Cleaner.objects.filter(
        is_cleaner=True,
        status=Cleaner.Status.ACTIVE,
        store_links__store=store,
        store_links__is_active=True,
        store_links__role=CleanerStore.Role.TS,
    ).order_by("display_name").distinct()
    return JsonResponse({"cleaners": [{"id": cleaner.pk, "name": cleaner.display_name} for cleaner in cleaners]})


@login_required
def assignment_form(request, pk=None):
    instance = get_object_or_404(ScheduleEntry, pk=pk) if pk else None
    city = current_city(request)
    form = ScheduleForm(request.POST or None, instance=instance, city_id=city.pk if city else None)
    if form.is_valid():
        try:
            with transaction.atomic():
                cleaner = Cleaner.objects.select_for_update().get(pk=form.cleaned_data["cleaner"].pk)
                entry = form.save(commit=False)
                entry.cleaner = cleaner
                entry.full_clean()
                entry.save()
            messages.success(request, "Назначение сохранено.")
            return redirect(f"/schedule/?month={entry.date:%Y-%m}&city={entry.store.city_id}")
        except Exception as exc:
            from django.core.exceptions import ValidationError
            if isinstance(exc, ValidationError):
                for error in exc.messages:
                    form.add_error(None, error)
            else:
                raise
    return render(request, "crm/form.html", {"form": form, "title": "Изменить назначение" if instance else "Новое назначение", "schedule_assignment_form": True})


@login_required
@require_POST
def assignment_delete(request, pk):
    entry = get_object_or_404(ScheduleEntry, pk=pk)
    month_text = entry.date.strftime("%Y-%m")
    city_id = entry.store.city_id
    entry.delete()
    messages.success(request, "Назначение снято с расписания.")
    return redirect(f"/schedule/?month={month_text}&city={city_id}")


@login_required
@user_passes_test(lambda user: user.is_superuser)
def settings_view(request):
    instance = AppSetting.get_solo()
    form = AppSettingForm(request.POST or None, instance=instance)
    if form.is_valid():
        form.save()
        messages.success(request, "Настройки сохранены.")
        return redirect("settings")
    cities = list(City.objects.filter(is_active=True, name__in=("Кемерово", "Томск")))
    cities.sort(key=lambda city: {"Томск": 0, "Кемерово": 1}.get(city.name, 99))
    workbooks = {book.city_id: book for book in RegistryWorkbook.objects.filter(city__in=cities)}
    return render(request, "crm/settings.html", {
        "form": form,
        "title": "Настройки приложения",
        "help_text": "Ключ передаётся браузеру для загрузки Яндекс.Карт. Ограничьте его по HTTP Referer в кабинете Яндекса.",
        "registry_export_cities": cities,
        "workbook_uploads": [{"city": city, "book": workbooks.get(city.pk)} for city in cities],
    })


@login_required
def export_report(request):
    city = current_city(request)
    year, month, month_text = month_value(request)
    entries = ScheduleEntry.objects.select_related("store__city", "cleaner").filter(date__year=year, date__month=month)
    if city:
        entries = entries.filter(store__city=city)
    store_id = request.GET.get("store", "")
    cleaner_id = request.GET.get("cleaner", "")
    if store_id.isdigit():
        entries = entries.filter(store_id=store_id)
    if cleaner_id.isdigit():
        entries = entries.filter(cleaner_id=cleaner_id)
    entries = entries.order_by("date", "store__city__name", "store__name", "cleaner__display_name")

    wb = Workbook()
    detail = wb.active
    detail.title = "Назначения"
    headers = ["Дата", "День недели", "Город", "Магазин", "Адрес", "ТС", "Статус", "Начало", "Окончание", "Часы", "Комментарий"]
    detail.append(headers)
    totals = {}
    store_totals = {}
    for row, entry in enumerate(entries, start=2):
        cleaner_name = str(entry.cleaner)
        hours = entry.duration_hours
        detail.append([entry.date, RU_DAYS[entry.date.weekday()], entry.store.city.name, entry.store.name, entry.store.address, cleaner_name, entry.get_status_display(), entry.start_time, entry.end_time, float(hours), entry.comment])
        detail.cell(row, 1).number_format = "dd.mm.yyyy"
        detail.cell(row, 8).number_format = detail.cell(row, 9).number_format = "hh:mm"
        totals.setdefault(entry.cleaner_id, {"name": cleaner_name, "count": 0, "hours": Decimal("0"), "stores": {}})
        if entry.status == ScheduleEntry.Status.WORK:
            totals[entry.cleaner_id]["count"] += 1
            totals[entry.cleaner_id]["hours"] += hours
            totals[entry.cleaner_id]["stores"][str(entry.store)] = totals[entry.cleaner_id]["stores"].get(str(entry.store), Decimal("0")) + hours
            store_totals[(cleaner_name, str(entry.store))] = store_totals.get((cleaner_name, str(entry.store)), Decimal("0")) + hours
    summary = wb.create_sheet("Сводка")
    summary.append(["ТС", "Рабочих назначений", "Всего часов", "Магазины (часы)"])
    for _, data in sorted(totals.items(), key=lambda item: (item[1]["name"], item[0])):
        summary.append([data["name"], data["count"], float(data["hours"]), "; ".join(f"{store}: {hours:g}" for store, hours in sorted(data["stores"].items()))])
    for sheet in (detail, summary):
        for cells in sheet:
            for cell in cells:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="183C34")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        for column in sheet.columns:
            letter = get_column_letter(column[0].column)
            width = min(48, max(12, max(len(str(c.value or "")) for c in column) + 2))
            sheet.column_dimensions[letter].width = width
    for row in range(2, summary.max_row + 1):
        summary.cell(row, 3).number_format = "0.00"
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="cleaning-report-{month_text}.xlsx"'
    wb.save(response)
    return response
