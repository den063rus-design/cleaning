"""Сборка актуального реестра в исходном блочном формате Excel."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from .models import Cleaner, CleanerStore, RegistrySource, Store


HEADERS = ["", "мм/сотрудник", "", "адрес/контакт", "примечание", "смена", "ФОТ", ""]
ROLE_LABELS = dict(CleanerStore.Role.choices)
EMPLOYMENT_LABELS = {
    "official": "оф",
    "gph": "ГПХ",
    "unofficial": "неоф",
}
CITY_WIDTHS = {
    "Томск": {"A": 13, "B": 37.71, "C": 11.43, "D": 24.57, "E": 52, "F": 11, "G": 15.43, "H": 24},
    "Кемерово": {"A": 13, "B": 34.43, "C": 13, "D": 20, "E": 68.71, "F": 16.14, "G": 18.86, "H": 24},
}

THIN_GREEN = Side(style="thin", color="DCE8E1")
HEADER_FILL = PatternFill("solid", fgColor="E8F1EC")
STORE_FILL = PatternFill("solid", fgColor="F2F7F4")
HEADER_FONT = Font(name="Arial", size=10, bold=True, color="173C33")
BODY_FONT = Font(name="Arial", size=10, color="263B34")
STORE_FONT = Font(name="Arial", size=10, bold=True, color="173C33")


def _source_rows(store_ids):
    """Возвращает первый исходный снимок магазина и каждой его позиции."""
    store_sources, link_sources = {}, {}
    sources = RegistrySource.objects.filter(store_id__in=store_ids).order_by("pk")
    for source in sources.iterator():
        if source.link_id:
            link_sources.setdefault(source.link_id, source.snapshot)
        else:
            store_sources.setdefault(source.store_id, source.snapshot)
    return store_sources, link_sources


def _raw_cells(snapshot):
    if isinstance(snapshot, list):
        return [str(value or "") for value in snapshot[:8]] + [""] * max(0, 8 - len(snapshot))
    return [""] * 8


def _notes_without_import_metadata(note):
    """Отделяет текстовые примечания от полей, уже выгружаемых в C, G и H."""
    clean, metadata = [], {"employment": "", "fot": "", "extra": "", "vacancy_phone": ""}
    prefixes = {
        "Исходное трудоустройство (C): ": "employment",
        "Исходное значение G: ": "fot",
        "Дополнительно (H): ": "extra",
        "Контакт незаполненной позиции: ": "vacancy_phone",
    }
    for line in (note or "").splitlines():
        matched = next(((prefix, key) for prefix, key in prefixes.items() if line.startswith(prefix)), None)
        if matched:
            prefix, key = matched
            metadata[key] = line[len(prefix):]
        elif line:
            clean.append(line)
    return "\n".join(clean), metadata


def _store_extra(store):
    parts = [store.note.strip()] if store.note.strip() else []
    if store.opening_hours:
        parts.append(f"График работы: {store.opening_hours}")
    if store.has_coordinates:
        parts.append(f"Геоточка: {store.latitude}, {store.longitude}")
    if store.status == Store.Status.ARCHIVED:
        parts.append("Статус CRM: Архивный")
    return "\n".join(parts)


def _link_row(link, raw):
    raw_cells = _raw_cells(raw)
    note, metadata = _notes_without_import_metadata(link.note)
    cleaner = link.cleaner

    if cleaner:
        display_name = cleaner.display_name
        phone = cleaner.phone
        if cleaner.note.strip():
            note = "\n".join(value for value in (cleaner.note.strip(), note) if value)
    else:
        display_name = ""
        phone = raw_cells[3] or metadata["vacancy_phone"]

    employment = EMPLOYMENT_LABELS.get(link.employment)
    if employment is None:
        employment = raw_cells[2] or metadata["employment"]

    extra_parts = [value for value in (raw_cells[7], metadata["extra"]) if value]
    if cleaner and cleaner.status == Cleaner.Status.ARCHIVED:
        extra_parts.append("Статус сотрудника CRM: Архивный")

    return [
        ROLE_LABELS.get(link.role, link.role),
        display_name,
        employment,
        phone,
        note or raw_cells[4],
        link.individual_schedule,
        raw_cells[6] or metadata["fot"],
        "\n".join(dict.fromkeys(extra_parts)),
    ]


def build_registry_workbook(city):
    """Создаёт книгу для одного города с текущими данными реестра."""
    stores = list(Store.objects.filter(city=city).order_by("name", "address", "pk"))
    store_sources, link_sources = _source_rows([store.pk for store in stores])

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Лист1"
    sheet.append(HEADERS)
    sheet.row_dimensions[1].height = 20
    for column, width in CITY_WIDTHS.get(city.name, CITY_WIDTHS["Кемерово"]).items():
        sheet.column_dimensions[column].width = width

    for cell in sheet[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = Border(bottom=THIN_GREEN)

    for store in stores:
        row_number = sheet.max_row + 1
        sheet.append([
            store.source_number or _raw_cells(store_sources.get(store.pk))[0],
            store.name,
            "",
            store.address,
            "",
            store.cleaning_mode,
            store.source_fot,
            _store_extra(store),
        ])
        sheet.merge_cells(start_row=row_number, start_column=4, end_row=row_number, end_column=5)
        sheet.row_dimensions[row_number].height = 30
        for cell in sheet[row_number]:
            cell.font = STORE_FONT
            cell.fill = STORE_FILL
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=THIN_GREEN)

        links = list(store.cleaner_links.filter(is_active=True).select_related("cleaner"))
        role_order = {role: index for index, role in enumerate(ROLE_LABELS)}
        links.sort(key=lambda link: (role_order.get(link.role, len(role_order)), link.pk))
        for link in links:
            row_number = sheet.max_row + 1
            sheet.append(_link_row(link, link_sources.get(link.pk)))
            sheet.row_dimensions[row_number].height = 30
            for cell in sheet[row_number]:
                cell.font = BODY_FONT
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.border = Border(bottom=THIN_GREEN)

    # Сохраняем значения как текст, чтобы строки с «=» не стали формулами Excel.
    for row in sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"

    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:1"
    sheet.sheet_format.defaultRowHeight = 18

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
