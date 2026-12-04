from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST

from .import_parser import LOCATIONS
from .models import City, RegistryWorkbook
from .registry_views import registry_access
from .workbook_forms import RegistryWorkbookUploadForm
from .workbook_sync import StaleWorkbookError, bind_workbook, build_workbook_payload, save_workbook_cell


CITY_ORDER = {"Томск": 0, "Кемерово": 1}


def _editor_context(request, selected_city_id=None):
    cities = list(City.objects.filter(name__in=LOCATIONS, is_active=True))
    cities.sort(key=lambda city: CITY_ORDER.get(city.name, 99))
    books = {book.city_id: book for book in RegistryWorkbook.objects.filter(city__in=cities)}
    if selected_city_id is None:
        requested = request.GET.get("city", "")
        selected_city_id = int(requested) if requested.isdigit() else (cities[0].pk if cities else None)
    if selected_city_id not in {city.pk for city in cities}:
        selected_city_id = cities[0].pk if cities else None
    return {
        "cities": cities,
        "books_by_city": books,
        "city_items": [{"city": city, "book": books.get(city.pk)} for city in cities],
        "selected_city_id": selected_city_id,
    }


@registry_access
def editor(request):
    return render(request, "crm/workbook_editor.html", _editor_context(request))


@registry_access
def city_data(request, city_id):
    city = get_object_or_404(City, pk=city_id, name__in=LOCATIONS, is_active=True)
    workbook = get_object_or_404(RegistryWorkbook, city=city)
    try:
        return JsonResponse(build_workbook_payload(workbook))
    except ValidationError as error:
        return JsonResponse({"error": " ".join(error.messages)}, status=422)


@login_required
@user_passes_test(lambda user: user.is_superuser)
@require_POST
def settings_upload(request):
    form = RegistryWorkbookUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = [str(error) for field_errors in form.errors.values() for error in field_errors]
        messages.error(request, "Не удалось загрузить книгу: " + " ".join(errors))
        return redirect("settings")
    city = form.cleaned_data["city"]
    uploaded = form.cleaned_data["file"]
    content = uploaded.read()
    try:
        bind_workbook(city, content, uploaded.name)
    except (ValidationError, ValueError) as error:
        message = " ".join(error.messages) if isinstance(error, ValidationError) else str(error)
        messages.error(request, f"Книга «{city.name}» не загружена: {message}")
        return redirect("settings")
    messages.success(request, f"Книга «{city.name}» подключена. Данные синхронизированы с CRM, оформление исходного листа сохранено.")
    return redirect(f"{reverse('workbook_editor')}?city={city.pk}")


@registry_access
def download(request, pk):
    workbook = get_object_or_404(RegistryWorkbook, pk=pk)
    response = HttpResponse(
        bytes(workbook.content),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = content_disposition_header(True, workbook.original_name)
    return response


@registry_access
@require_POST
def update_cell(request, pk):
    try:
        result = save_workbook_cell(
            pk,
            request.POST.get("sheet", ""),
            request.POST.get("address", ""),
            request.POST.get("value", ""),
            request.POST.get("revision", "0"),
        )
    except StaleWorkbookError as error:
        return JsonResponse({"error": str(error)}, status=409)
    except RegistryWorkbook.DoesNotExist:
        return JsonResponse({"error": "Книга Excel не найдена. Обновите страницу."}, status=404)
    except (ValidationError, ValueError, TypeError) as error:
        message = " ".join(error.messages) if isinstance(error, ValidationError) else str(error)
        return JsonResponse({"error": message or "Не удалось сохранить ячейку."}, status=400)
    return JsonResponse(result)
