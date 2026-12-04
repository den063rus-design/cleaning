from copy import copy
from datetime import date, datetime, time
from io import BytesIO
import re
import xml.etree.ElementTree as ElementTree

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.cell_range import CellRange

from .import_parser import ROLES, normalized, parse_workbook, phone_key, source_key, text
from .known_coordinates import apply_known_coordinates
from .models import Cleaner, CleanerStore, RegistrySource, RegistryWorkbook, Store


STORE_COLUMNS = {1: "source_number", 2: "name", 4: "address", 5: "note", 6: "cleaning_mode", 7: "source_fot", 8: "note"}
ROLE_VALUES = {normalized(label): value for value, label in CleanerStore.Role.choices}
ROLE_VALUES.update(ROLES)
EMPLOYMENT_VALUES = {
    "": CleanerStore.Employment.UNKNOWN,
    "оф": CleanerStore.Employment.OFFICIAL,
    "оф.": CleanerStore.Employment.OFFICIAL,
    "официально": CleanerStore.Employment.OFFICIAL,
    "гпх": CleanerStore.Employment.GPH,
    "неоф": CleanerStore.Employment.UNOFFICIAL,
    "неоф.": CleanerStore.Employment.UNOFFICIAL,
    "неофициально": CleanerStore.Employment.UNOFFICIAL,
    "не указано": CleanerStore.Employment.UNKNOWN,
}
EMPLOYMENT_LABELS = {
    CleanerStore.Employment.OFFICIAL: "оф",
    CleanerStore.Employment.GPH: "ГПХ",
    CleanerStore.Employment.UNOFFICIAL: "неоф",
    CleanerStore.Employment.UNKNOWN: "",
}
EXTRA_NOTE_PREFIX = "Дополнительно (H): "
SOURCE_G_NOTE_PREFIX = "Исходное значение G: "


class StaleWorkbookError(Exception):
    pass


def _open_workbook(content):
    try:
        return load_workbook(BytesIO(bytes(content)), data_only=False)
    except Exception as error:
        raise ValidationError("Не удалось открыть сохранённую книгу Excel. Загрузите её ещё раз.") from error


def _theme_colors(workbook):
    if not workbook.loaded_theme:
        return []
    try:
        root = ElementTree.fromstring(workbook.loaded_theme)
    except ElementTree.ParseError:
        return []
    namespace = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    scheme = root.find(".//a:clrScheme", namespace)
    if scheme is None:
        return []
    theme_order = {
        "lt1": 0,
        "dk1": 1,
        "lt2": 2,
        "dk2": 3,
        "accent1": 4,
        "accent2": 5,
        "accent3": 6,
        "accent4": 7,
        "accent5": 8,
        "accent6": 9,
        "hlink": 10,
        "folHlink": 11,
    }
    colors = [None] * len(theme_order)
    for entry in list(scheme):
        index = theme_order.get(entry.tag.rsplit("}", 1)[-1])
        if index is None:
            continue
        value = next(iter(entry), None)
        if value is None:
            colors[index] = None
        else:
            colors[index] = value.attrib.get("lastClr") or value.attrib.get("val")
    return colors


def _tinted_color(value, tint):
    if not value or tint == 0:
        return value
    try:
        channels = [int(value[index:index + 2], 16) for index in (0, 2, 4)]
        if tint < 0:
            channels = [round(channel * (1 + tint)) for channel in channels]
        else:
            channels = [round(channel * (1 - tint) + 255 * tint) for channel in channels]
        return "".join(f"{max(0, min(255, channel)):02X}" for channel in channels)
    except (TypeError, ValueError):
        return value


def _color_value(color, theme_colors):
    if color is None:
        return None
    value = None
    if color.type == "rgb" and color.rgb:
        value = str(color.rgb)[-6:]
    elif color.type == "indexed" and color.indexed is not None and color.indexed < len(COLOR_INDEX):
        value = str(COLOR_INDEX[color.indexed])[-6:]
    elif color.type == "theme" and color.theme is not None and color.theme < len(theme_colors):
        value = theme_colors[color.theme]
    return f"#{_tinted_color(value, color.tint or 0)}" if value else None


def _border_css(side, theme_colors):
    if not side or not side.style:
        return None
    line_styles = {
        "hair": "1px dotted", "thin": "1px solid", "dotted": "1px dotted", "dashed": "1px dashed",
        "dashDot": "1px dashed", "dashDotDot": "1px dashed", "mediumDashed": "2px dashed",
        "mediumDashDot": "2px dashed", "mediumDashDotDot": "2px dashed", "slantDashDot": "2px dashed",
        "medium": "2px solid", "thick": "3px solid", "double": "3px double",
    }
    line = line_styles.get(side.style, "1px solid")
    color = _color_value(side.color, theme_colors) or "#202020"
    return f"{line} {color}"


def _style_map(workbook, cell):
    theme_colors = _theme_colors(workbook)
    font = cell.font
    alignment = cell.alignment
    result = {
        "fontFamily": font.name or "Arial",
        "fontSize": f"{font.sz or 11}pt",
        "fontWeight": "700" if font.bold else "400",
        "fontStyle": "italic" if font.italic else "normal",
        "textDecoration": "underline" if font.underline else "none",
        "textAlign": {"general": "left", "distributed": "left", "justify": "left"}.get(alignment.horizontal, alignment.horizontal or "left"),
        "verticalAlign": {"center": "middle", "distributed": "middle", "justify": "middle"}.get(alignment.vertical, alignment.vertical or "middle"),
        "whiteSpace": "pre-wrap" if alignment.wrap_text else "pre",
        "paddingLeft": f"{4 + (alignment.indent or 0) * 4}px",
    }
    font_color = _color_value(font.color, theme_colors)
    fill = cell.fill
    fill_color = _color_value(fill.fgColor, theme_colors) if fill.fill_type == "solid" else None
    if font_color:
        result["color"] = font_color
    if fill_color:
        result["backgroundColor"] = fill_color
    for edge, side in (("Top", cell.border.top), ("Right", cell.border.right), ("Bottom", cell.border.bottom), ("Left", cell.border.left)):
        border = _border_css(side, theme_colors)
        if border:
            result[f"border{edge}"] = border
    return result


def _cell_display(value, number_format=""):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, (int, float)) and re.fullmatch(r"0+", number_format or ""):
        return str(int(value)).zfill(len(number_format))
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def build_workbook_payload(registry_workbook):
    workbook = _open_workbook(registry_workbook.content)
    try:
        if registry_workbook.sheet_name not in workbook.sheetnames:
            raise ValidationError("Лист, сохранённый в настройках книги, отсутствует в файле.")
        sheet = workbook[registry_workbook.sheet_name]
        merged_anchors = {}
        merged_children = set()
        for merged in sheet.merged_cells.ranges:
            bounds = CellRange(str(merged))
            merged_anchors[(bounds.min_row, bounds.min_col)] = (bounds.max_row - bounds.min_row + 1, bounds.max_col - bounds.min_col + 1)
            for row in range(bounds.min_row, bounds.max_row + 1):
                for column in range(bounds.min_col, bounds.max_col + 1):
                    if (row, column) != (bounds.min_row, bounds.min_col):
                        merged_children.add((row, column))

        styles = {}
        rows = []
        for row_number in range(1, sheet.max_row + 1):
            cells = []
            for column in range(1, sheet.max_column + 1):
                if (row_number, column) in merged_children:
                    continue
                cell = sheet.cell(row_number, column)
                style_id = cell.style_id
                if style_id not in styles:
                    styles[style_id] = _style_map(workbook, cell)
                row_span, column_span = merged_anchors.get((row_number, column), (1, 1))
                cells.append({
                    "address": cell.coordinate,
                    "value": _cell_display(cell.value, cell.number_format),
                    "style": style_id,
                    "rowSpan": row_span,
                    "columnSpan": column_span,
                    "editable": cell.data_type != "f" and not isinstance(cell, MergedCell),
                })
            dimension = sheet.row_dimensions[row_number]
            height = round(dimension.height * 96 / 72) if dimension.height else None
            rows.append({"number": row_number, "height": height, "hidden": bool(dimension.hidden), "cells": cells})

        columns = []
        for column in range(1, sheet.max_column + 1):
            letter = get_column_letter(column)
            dimension = sheet.column_dimensions.get(letter)
            width = dimension.width if dimension and dimension.width else sheet.sheet_format.defaultColWidth or 8.43
            columns.append({"width": 0 if dimension and dimension.hidden else round(width * 7 + 5)})
        return {
            "id": registry_workbook.pk,
            "city": registry_workbook.city.name,
            "sheet": sheet.title,
            "revision": registry_workbook.revision,
            "updated": registry_workbook.updated_at.isoformat(),
            "maxRow": sheet.max_row,
            "maxColumn": sheet.max_column,
            "columns": columns,
            "rows": rows,
            "styles": styles,
        }
    finally:
        workbook.close()


def _row_values(sheet, row_number):
    return [text(sheet.cell(row_number, column).value) for column in range(1, 9)]


def _save_source_snapshot(source, sheet, row_number):
    source.snapshot = _row_values(sheet, row_number)
    source.save(update_fields=["snapshot"])


def _store_note_from_row(sheet, row_number):
    parts = [text(sheet.cell(row_number, column).value).strip() for column in (5, 8)]
    return "\n".join(part for part in parts if part)


def _staff_note_from_values(values):
    main, extra_h, extra_g = (text(values[index]).strip() for index in (4, 7, 6))
    parts = [main]
    if extra_h:
        parts.append(f"{EXTRA_NOTE_PREFIX}{extra_h}")
    if extra_g:
        parts.append(f"{SOURCE_G_NOTE_PREFIX}{extra_g}")
    return "\n".join(part for part in parts if part)


def _staff_note_from_row(sheet, row_number):
    return _staff_note_from_values(_row_values(sheet, row_number))


def _split_staff_note(note):
    main, extra_h, extra_g = [], [], []
    for line in note.splitlines():
        if line.startswith(EXTRA_NOTE_PREFIX):
            extra_h.append(line[len(EXTRA_NOTE_PREFIX):])
        elif line.startswith(SOURCE_G_NOTE_PREFIX):
            extra_g.append(line[len(SOURCE_G_NOTE_PREFIX):])
        else:
            main.append(line)
    return "\n".join(main).strip(), "\n".join(extra_h).strip(), "\n".join(extra_g).strip()


def _write_store_row(source, sheet):
    row = source.row_number
    store = source.store
    if store.status != Store.Status.ACTIVE:
        for column in range(1, 9):
            sheet.cell(row, column).value = None
        _save_source_snapshot(source, sheet, row)
        return
    old = source.snapshot if isinstance(source.snapshot, list) and len(source.snapshot) >= 8 else None
    current_note = _store_note_from_row(sheet, row)
    previous_note = "\n".join(part for part in ((old[4] or "").strip(), (old[7] or "").strip()) if part) if old else None
    sheet.cell(row, 1).value = store.source_number or None
    sheet.cell(row, 2).value = store.name or None
    sheet.cell(row, 4).value = store.address or None
    if old is None or store.note != previous_note:
        sheet.cell(row, 5).value = store.note or None
        sheet.cell(row, 8).value = None
    sheet.cell(row, 6).value = store.cleaning_mode or None
    sheet.cell(row, 7).value = store.source_fot or None
    _save_source_snapshot(source, sheet, row)


def _write_link_row(source, sheet):
    row = source.row_number
    link = source.link
    if not link.is_active or (link.cleaner_id and link.cleaner.status != Cleaner.Status.ACTIVE):
        sheet.cell(row, 2).value = None
        sheet.cell(row, 3).value = None
        sheet.cell(row, 4).value = None
        sheet.cell(row, 5).value = None
        sheet.cell(row, 6).value = None
        sheet.cell(row, 7).value = None
        sheet.cell(row, 8).value = None
    else:
        old = source.snapshot if isinstance(source.snapshot, list) and len(source.snapshot) >= 8 else None
        current_note = _staff_note_from_row(sheet, row)
        previous_note = _staff_note_from_values(old) if old else ""
        sheet.cell(row, 1).value = link.get_role_display() or None
        sheet.cell(row, 2).value = str(link.cleaner) if link.cleaner_id else None
        sheet.cell(row, 3).value = EMPLOYMENT_LABELS.get(link.employment, "") or None
        sheet.cell(row, 4).value = link.cleaner.phone or None if link.cleaner_id else None
        if old is None or link.note != previous_note:
            main, extra_h, extra_g = _split_staff_note(link.note)
            sheet.cell(row, 5).value = main or None
            sheet.cell(row, 7).value = extra_g or None
            sheet.cell(row, 8).value = extra_h or None
        sheet.cell(row, 6).value = link.individual_schedule or None
    _save_source_snapshot(source, sheet, row)


def _snapshot(values):
    return [text(value) for value in values]


def _store_match(city, group, allow_missing=False):
    stores = list(Store.objects.filter(city=city))
    if group["number"]:
        matches = [store for store in stores if normalized(store.source_number) == normalized(group["number"])]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValidationError(f"В городе «{city.name}» несколько магазинов с номером «{group['number']}».")
    name, address = normalized(group["name"]), normalized(group["address"])
    matches = [store for store in stores if
               (name and normalized(store.name) == name) or (address and normalized(store.address) == address)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        if allow_missing:
            return None
        raise ValidationError(f"Магазин из строки {group['row']} («{group['name'] or group['address']}») не найден в CRM. Сначала свяжите его через импорт реестра.")
    raise ValidationError(f"Магазин из строки {group['row']} неоднозначен: в CRM найдено несколько совпадений.")


def _link_match(store, person, allow_missing=False):
    links = list(CleanerStore.objects.filter(store=store).select_related("cleaner"))
    exact_key = phone_key(person["phone"])
    person_name = normalized(person["name"])
    matches = []
    for link in links:
        if link.role != person["role"] and not link.cleaner_id:
            continue
        if link.cleaner_id:
            exact_phone = exact_key and phone_key(link.cleaner.phone) == exact_key
            exact_name = person_name and normalized(str(link.cleaner)) == person_name
            if exact_phone or exact_name:
                matches.append(link)
        elif not person_name and not exact_key and link.role == person["role"]:
            matches.append(link)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        if allow_missing:
            return None
        raise ValidationError(f"Сотрудник из строки {person['row']} магазина «{store}» не найден в CRM. Сначала свяжите его через импорт реестра.")
    raise ValidationError(f"Сотрудник из строки {person['row']} магазина «{store}» неоднозначен: найдено несколько совпадений.")


@transaction.atomic
def bind_workbook(city, content, original_name):
    parsed = parse_workbook(content, city.name)
    workbook = _open_workbook(content)
    try:
        previous_book = RegistryWorkbook.objects.select_for_update().filter(city=city).first()
        previous_sheet = previous_book.sheet_name if previous_book else ""
        previous_sources = list(RegistrySource.objects.select_related("store", "link", "link__cleaner").filter(
            store__city=city,
            sheet_name=previous_sheet,
            row_number__isnull=False,
        )) if previous_book else []
        previous_link_rows = {
            (item.sheet_name, item.row_number): item
            for item in previous_sources if item.link_id
        }
        source_lookup = {item.key: item for item in RegistrySource.objects.select_related("store", "link", "link__cleaner").filter(store__city=city)}
        RegistrySource.objects.filter(store__city=city, row_number__isnull=False).update(sheet_name="", row_number=None)
        current_store_ids = set()
        current_link_ids = set()
        for group in parsed["stores"]:
            source = source_lookup.get(group["key"])
            store = source.store if source else _store_match(city, group, allow_missing=True)
            if store is None:
                store = Store(city=city)
            store.status = Store.Status.ACTIVE
            store.name = group["name"]
            store.address = group["address"]
            store.source_number = group["number"]
            store.cleaning_mode = group["cleaning_mode"]
            store.source_fot = group["source_fot"]
            store.note = group["note"]
            store.review_notes = "\n".join(group["review"])
            store.full_clean()
            store.save()
            apply_known_coordinates(store)
            current_store_ids.add(store.pk)
            source, _ = RegistrySource.objects.update_or_create(
                key=group["key"],
                defaults={"store": store, "link": None, "sheet_name": group["sheet"],
                          "row_number": group["row"], "snapshot": _snapshot(group["raw"])},
            )
            for person in group["people"]:
                link_source = source_lookup.get(person["key"]) or previous_link_rows.get((person["sheet"], person["row"]))
                try:
                    link = _link_match(store, person, allow_missing=True)
                except ValidationError:
                    if link_source and link_source.link_id:
                        link = None
                    else:
                        raise
                if link is None and link_source and link_source.link_id:
                    link = link_source.link
                if link is None:
                    link = CleanerStore(store=store, role=person["role"])
                if link.store_id and link.store_id != store.pk:
                    raise ValidationError(f"Строка {person['row']}: сотрудник в CRM привязан к другому магазину.")
                link.store = store
                link.role = person["role"]
                link.employment = person["employment"]
                link.individual_schedule = person["individual_schedule"]
                link.note = person["note"]
                link.review_notes = "\n".join(person["review"])
                link.is_active = True
                link.end_date = None
                if person["name"]:
                    link.cleaner = _new_or_existing_cleaner(link, person["name"], person["phone"], person["role"])
                    link.cleaner.status = Cleaner.Status.ACTIVE
                    link.cleaner.save(update_fields=["status"])
                else:
                    link.cleaner = None
                link.full_clean()
                link.save()
                if person["role"] == CleanerStore.Role.TS and link.cleaner_id and not link.cleaner.is_cleaner:
                    link.cleaner.is_cleaner = True
                    link.cleaner.save(update_fields=["is_cleaner"])
                if person["role"] == CleanerStore.Role.JANITOR:
                    Store.objects.filter(pk=store.pk).update(needs_janitor=True)
                current_link_ids.add(link.pk)
                RegistrySource.objects.update_or_create(
                    key=person["key"],
                    defaults={"store": store, "link": link, "sheet_name": person["sheet"],
                              "row_number": person["row"], "snapshot": _snapshot(person["raw"])},
                )

        if previous_book:
            old_store_ids = {item.store_id for item in previous_sources if not item.link_id}
            old_link_ids = {item.link_id for item in previous_sources if item.link_id}
            removed_link_ids = old_link_ids - current_link_ids
            removed_store_ids = old_store_ids - current_store_ids
            affected_cleaner_ids = set(CleanerStore.objects.filter(
                pk__in=removed_link_ids,
                is_active=True,
                cleaner__isnull=False,
            ).values_list("cleaner_id", flat=True))
            CleanerStore.objects.filter(pk__in=removed_link_ids, is_active=True).update(
                is_active=False,
                end_date=timezone.localdate(),
            )
            Store.objects.filter(pk__in=removed_store_ids, status=Store.Status.ACTIVE).update(status=Store.Status.ARCHIVED)
            if removed_store_ids:
                affected_cleaner_ids.update(CleanerStore.objects.filter(
                    store_id__in=removed_store_ids,
                    is_active=True,
                    cleaner__isnull=False,
                ).values_list("cleaner_id", flat=True))
                CleanerStore.objects.filter(store_id__in=removed_store_ids, is_active=True).update(
                    is_active=False,
                    end_date=timezone.localdate(),
                )
            for cleaner in Cleaner.objects.filter(pk__in=affected_cleaner_ids, status=Cleaner.Status.ACTIVE):
                if not cleaner.store_links.filter(is_active=True, store__status=Store.Status.ACTIVE).exists():
                    cleaner.status = Cleaner.Status.ARCHIVED
                    cleaner.save(update_fields=["status"])

        sheet_name = workbook.active.title
        record, _ = RegistryWorkbook.objects.select_for_update().get_or_create(city=city, defaults={
            "original_name": original_name,
            "sheet_name": sheet_name,
            "content": content,
        })
        record.original_name = original_name
        record.sheet_name = sheet_name
        record.content = content
        record.revision += 1
        record.save(update_fields=["original_name", "sheet_name", "content", "revision", "updated_at"])
        _sync_book_rows(record, workbook)
        _save_workbook(record, workbook, increment=False)
        sync_cities_to_workbooks([city.pk])
        return record
    finally:
        workbook.close()


def _save_workbook(registry_workbook, workbook, increment=True):
    content = BytesIO()
    workbook.save(content)
    registry_workbook.content = content.getvalue()
    if increment:
        registry_workbook.revision += 1
    registry_workbook.save(update_fields=["content", "revision", "updated_at"])


def _sync_book_rows(registry_workbook, workbook):
    sources = RegistrySource.objects.select_related("store", "link", "link__cleaner").filter(
        store__city=registry_workbook.city,
        sheet_name=registry_workbook.sheet_name,
        row_number__isnull=False,
    ).order_by("row_number", "pk")
    for source in sources:
        if source.sheet_name not in workbook.sheetnames:
            continue
        sheet = workbook[source.sheet_name]
        if source.row_number > sheet.max_row:
            continue
        if source.link_id:
            _write_link_row(source, sheet)
        else:
            _write_store_row(source, sheet)


def _row_source(registry_workbook, sheet_name, row_number, lock=False):
    queryset = RegistrySource.objects.select_related("store", "link", "link__cleaner").filter(
        store__city=registry_workbook.city, sheet_name=sheet_name, row_number=row_number,
    )
    if lock:
        queryset = queryset.select_for_update()
    return queryset.first()


def _bind_new_row(registry_workbook, sheet, row_number):
    """Создаёт связь с CRM для новой строки магазина или сотрудника."""
    values = _row_values(sheet, row_number)
    label, name, employment, phone, note, mode, fot, extra = values
    normalized_label = normalized(label)

    if normalized_label in ROLE_VALUES:
        store_source = RegistrySource.objects.filter(
            store__city=registry_workbook.city,
            sheet_name=sheet.title,
            link__isnull=True,
            row_number__lt=row_number,
        ).order_by("-row_number").first()
        if not store_source:
            raise ValidationError("Перед строкой сотрудника сначала укажите магазин.")
        person = {"row": row_number, "role": ROLE_VALUES[normalized_label], "name": name,
                  "phone": phone, "sheet": sheet.title}
        employment_key = normalized(employment)
        if employment_key not in EMPLOYMENT_VALUES:
            raise ValidationError("В ячейке трудоустройства укажите «оф», «ГПХ», «неоф» или оставьте её пустой.")
        link = _link_match(store_source.store, person, allow_missing=True)
        if link is None:
            link = CleanerStore(store=store_source.store, role=person["role"])
        link.store = store_source.store
        link.role = person["role"]
        link.employment = EMPLOYMENT_VALUES[employment_key]
        link.individual_schedule = mode
        link.note = _staff_note_from_row(sheet, row_number)
        link.review_notes = ""
        link.is_active = True
        link.end_date = None
        if name.strip():
            link.cleaner = _new_or_existing_cleaner(link, name, phone, link.role)
            if link.cleaner.status != Cleaner.Status.ACTIVE:
                link.cleaner.status = Cleaner.Status.ACTIVE
                link.cleaner.save(update_fields=["status"])
        else:
            link.cleaner = None
        link.full_clean()
        link.save()
        if link.role == CleanerStore.Role.TS and link.cleaner_id and not link.cleaner.is_cleaner:
            link.cleaner.is_cleaner = True
            link.cleaner.save(update_fields=["is_cleaner"])
        if link.role == CleanerStore.Role.JANITOR:
            Store.objects.filter(pk=link.store_id).update(needs_janitor=True)
        key = _make_source_key(link.store.city, sheet.title, f"crm-link-{link.pk}", "привязка")
        source, _ = RegistrySource.objects.update_or_create(
            key=key,
            defaults={"store": link.store, "link": link, "sheet_name": sheet.title,
                      "row_number": row_number, "snapshot": values},
        )
        return source

    is_numbered_store = bool(re.fullmatch(r"\d+", normalized_label))
    is_unnumbered_store = not normalized_label and bool(name.strip()) and bool(values[3].strip())
    if is_numbered_store or is_unnumbered_store:
        if not name.strip() and not values[3].strip():
            return None
        group = {"row": row_number, "number": normalized_label, "name": name,
                 "address": values[3], "sheet": sheet.title}
        store = _store_match(registry_workbook.city, group, allow_missing=True)
        if store is None:
            store = Store(city=registry_workbook.city)
        store.status = Store.Status.ACTIVE
        store.source_number = normalized_label
        store.name = name
        store.address = values[3]
        store.note = _store_note_from_row(sheet, row_number)
        store.cleaning_mode = mode
        store.source_fot = fot
        store.full_clean()
        store.save()
        apply_known_coordinates(store)
        key = _make_source_key(store.city, sheet.title, f"crm-store-{store.pk}", "магазин")
        source, _ = RegistrySource.objects.update_or_create(
            key=key,
            defaults={"store": store, "link": None, "sheet_name": sheet.title,
                      "row_number": row_number, "snapshot": values},
        )
        return source
    return None


def _new_or_existing_cleaner(link, name, phone, role):
    name = name.strip()
    if not name:
        if phone.strip():
            raise ValidationError("Укажите ФИО перед вводом телефона сотрудника.")
        return None
    cleaner = link.cleaner if link.cleaner_id else None
    if cleaner is None:
        phone_id = phone_key(phone)
        candidates = list(Cleaner.objects.all())
        matches = [candidate for candidate in candidates if
                   (phone_id and phone_key(candidate.phone) == phone_id) or normalized(str(candidate)) == normalized(name)]
        if len(matches) == 1:
            cleaner = matches[0]
        elif len(matches) > 1:
            raise ValidationError("В CRM найдено несколько людей с таким ФИО или телефоном. Сначала выберите человека в карточке магазина.")
    if cleaner is None:
        cleaner = Cleaner(display_name=name, phone=phone, is_cleaner=role == CleanerStore.Role.TS)
    else:
        cleaner.display_name = name
        cleaner.phone = phone
        if role == CleanerStore.Role.TS:
            cleaner.is_cleaner = True
    cleaner.full_clean()
    cleaner.save()
    return cleaner


def _sync_store_from_cell(source, sheet, column):
    store = source.store
    store.status = Store.Status.ACTIVE
    value = text(sheet.cell(source.row_number, column).value)
    field = STORE_COLUMNS.get(column)
    if field in {"source_number", "name", "address", "cleaning_mode", "source_fot"}:
        setattr(store, field, value.strip())
    elif field == "note":
        store.note = _store_note_from_row(sheet, source.row_number)
    if not store.name.strip() and not store.address.strip():
        raise ValidationError("У магазина должно быть название или адрес.")
    store.full_clean()
    store.save()
    apply_known_coordinates(store)
    _save_source_snapshot(source, sheet, source.row_number)
    return store


def _sync_link_from_cell(source, sheet, column):
    link = source.link
    row = source.row_number
    if column == 1:
        value = normalized(sheet.cell(row, 1).value)
        if not value:
            link.is_active = False
            link.end_date = timezone.localdate()
            link.save(update_fields=["is_active", "end_date"])
            _save_source_snapshot(source, sheet, row)
            return link
        role = ROLE_VALUES.get(value)
        if role is None:
            raise ValidationError("В ячейке роли укажите ДММ, ТММ, ТС или Дворник.")
        link.role = role
    elif column == 2:
        name = text(sheet.cell(row, 2).value).strip()
        phone = text(sheet.cell(row, 4).value).strip()
        link.cleaner = _new_or_existing_cleaner(link, name, phone, link.role)
        if link.cleaner_id and link.cleaner.status != Cleaner.Status.ACTIVE:
            link.cleaner.status = Cleaner.Status.ACTIVE
            link.cleaner.save(update_fields=["status"])
    elif column == 3:
        value = normalized(sheet.cell(row, 3).value)
        if value not in EMPLOYMENT_VALUES:
            raise ValidationError("В ячейке трудоустройства укажите «оф», «ГПХ», «неоф» или оставьте её пустой.")
        link.employment = EMPLOYMENT_VALUES[value]
    elif column == 4:
        phone = text(sheet.cell(row, 4).value).strip()
        if link.cleaner_id:
            link.cleaner.phone = phone
            link.cleaner.full_clean()
            link.cleaner.save(update_fields=["phone"])
        elif phone:
            raise ValidationError("Сначала укажите ФИО сотрудника в ячейке B этой строки.")
    elif column in (5, 7, 8):
        link.note = _staff_note_from_row(sheet, row)
    elif column == 6:
        link.individual_schedule = text(sheet.cell(row, 6).value)
    else:
        return None
    if not link.is_active:
        link.is_active = True
        link.end_date = None
    link.full_clean()
    link.save()
    if link.role == CleanerStore.Role.JANITOR:
        Store.objects.filter(pk=link.store_id).update(needs_janitor=True)
    if link.role == CleanerStore.Role.TS and link.cleaner_id and not link.cleaner.is_cleaner:
        link.cleaner.is_cleaner = True
        link.cleaner.save(update_fields=["is_cleaner"])
    _save_source_snapshot(source, sheet, row)
    return link


def _source_matches_object(source, instance):
    if isinstance(instance, Store):
        return not source.link_id and source.store_id == instance.pk
    if isinstance(instance, CleanerStore):
        return source.link_id == instance.pk
    if isinstance(instance, Cleaner):
        return source.link_id and source.link and source.link.cleaner_id == instance.pk
    return False


def _write_instance_rows(registry_workbook, workbook, instance):
    sources = RegistrySource.objects.select_related("store", "link", "link__cleaner").filter(
        store__city=registry_workbook.city,
        sheet_name=registry_workbook.sheet_name,
        row_number__isnull=False,
    )
    for source in sources:
        if not _source_matches_object(source, instance):
            continue
        if source.row_number > workbook[source.sheet_name].max_row:
            continue
        if source.link_id:
            _write_link_row(source, workbook[source.sheet_name])
        else:
            _write_store_row(source, workbook[source.sheet_name])
    return any(_source_matches_object(source, instance) for source in sources)


@transaction.atomic
def sync_cities_to_workbooks(city_ids):
    books = RegistryWorkbook.objects.select_related("city").filter(city_id__in=city_ids)
    for item in books:
        registry_workbook = RegistryWorkbook.objects.select_for_update().select_related("city").get(pk=item.pk)
        workbook = _open_workbook(registry_workbook.content)
        try:
            _sync_book_rows(registry_workbook, workbook)
            for store in Store.objects.filter(
                city=registry_workbook.city,
                status=Store.Status.ACTIVE,
            ).order_by("pk"):
                store_source = RegistrySource.objects.filter(
                    store=store, link__isnull=True, sheet_name=registry_workbook.sheet_name,
                    row_number__isnull=False,
                ).first()
                if not store_source:
                    store_source = _add_store_row(registry_workbook, workbook, store)
                links = CleanerStore.objects.filter(store=store, is_active=True).filter(
                    Q(cleaner__isnull=True) | Q(cleaner__status=Cleaner.Status.ACTIVE)
                ).order_by("role", "pk")
                for link in links:
                    if not RegistrySource.objects.filter(
                        link=link, sheet_name=registry_workbook.sheet_name, row_number__isnull=False,
                    ).exists():
                        _add_link_row(registry_workbook, workbook, link)
            _save_workbook(registry_workbook, workbook)
        finally:
            workbook.close()


def _copy_row_style(sheet, source_row, target_row):
    for column in range(1, sheet.max_column + 1):
        source_cell = sheet.cell(source_row, column)
        target_cell = sheet.cell(target_row, column)
        if source_cell.has_style:
            target_cell._style = copy(source_cell._style)
        if source_cell.number_format:
            target_cell.number_format = source_cell.number_format
    if sheet.row_dimensions[source_row].height:
        sheet.row_dimensions[target_row].height = sheet.row_dimensions[source_row].height


def _insert_row(sheet, row_number, city, sheet_name):
    merges = [CellRange(str(item)) for item in sheet.merged_cells.ranges]
    shifted_merges = [
        CellRange(min_col=item.min_col, min_row=item.min_row + 1, max_col=item.max_col, max_row=item.max_row + 1)
        if item.min_row >= row_number else item
        for item in merges
    ]
    for item in list(sheet.merged_cells.ranges):
        sheet.unmerge_cells(str(item))
    heights = {index: dimension.height for index, dimension in sheet.row_dimensions.items() if index >= row_number and dimension.height}
    sheet.insert_rows(row_number, 1)
    for index in sorted(heights, reverse=True):
        sheet.row_dimensions[index + 1].height = heights[index]
    for item in shifted_merges:
        sheet.merge_cells(str(item))
    RegistrySource.objects.filter(store__city=city, sheet_name=sheet_name, row_number__gte=row_number).update(row_number=F("row_number") + 1)


def _make_source_key(city, sheet_name, label, suffix):
    return source_key(city.name, sheet_name, label, suffix)


def _add_store_row(registry_workbook, workbook, store):
    sheet = workbook[registry_workbook.sheet_name]
    mapped_stores = list(RegistrySource.objects.filter(
        store__city=store.city, sheet_name=sheet.title, link__isnull=True, row_number__isnull=False,
    ).order_by("row_number").values_list("row_number", flat=True))
    template_row = mapped_stores[0] if mapped_stores else min(max(2, sheet.max_row), 2)
    last_value_row = max((row for row in range(1, sheet.max_row + 1)
                          if any(sheet.cell(row, column).value is not None for column in range(1, sheet.max_column + 1))), default=1)
    row = last_value_row + 2
    _copy_row_style(sheet, template_row, row)
    if any(item.min_row == template_row and item.min_col == 4 and item.max_col == 5 for item in sheet.merged_cells.ranges):
        sheet.merge_cells(start_row=row, start_column=4, end_row=row, end_column=5)
    key = _make_source_key(store.city, sheet.title, f"crm-store-{store.pk}", "магазин")
    source = RegistrySource.objects.create(key=key, store=store, sheet_name=sheet.title, row_number=row, snapshot=[])
    _write_store_row(source, sheet)
    return source


def _add_link_row(registry_workbook, workbook, link):
    sheet = workbook[registry_workbook.sheet_name]
    store_source = RegistrySource.objects.filter(
        store=link.store, link__isnull=True, sheet_name=sheet.title, row_number__isnull=False,
    ).order_by("row_number").first()
    if not store_source:
        store_source = _add_store_row(registry_workbook, workbook, link.store)

    vacancy_sources = RegistrySource.objects.select_related("link").filter(
        store=link.store,
        link__is_active=True,
        link__cleaner__isnull=True,
        link__role=link.role,
        sheet_name=sheet.title,
        row_number__isnull=False,
    ).exclude(link=link).order_by("row_number")
    vacancy = vacancy_sources.first()
    if vacancy:
        vacancy.link.is_active = False
        vacancy.link.end_date = link.start_date
        vacancy.link.save(update_fields=["is_active", "end_date"])
        vacancy.link = link
        vacancy.save(update_fields=["link"])
        _write_link_row(vacancy, sheet)
        return vacancy

    next_store = RegistrySource.objects.filter(
        store__city=link.store.city, sheet_name=sheet.title, link__isnull=True,
        row_number__gt=store_source.row_number,
    ).order_by("row_number").first()
    if next_store:
        row = next_store.row_number
        template_row = store_source.row_number + 1
        other_rows = RegistrySource.objects.filter(store=link.store, sheet_name=sheet.title, link__isnull=False).order_by("row_number")
        same_role = other_rows.filter(link__role=link.role).first()
        if same_role:
            template_row = same_role.row_number
        elif other_rows.exists():
            template_row = other_rows.first().row_number
        _insert_row(sheet, row, link.store.city, sheet.title)
    else:
        last_value_row = max((candidate for candidate in range(1, sheet.max_row + 1)
                              if any(sheet.cell(candidate, column).value is not None for column in range(1, sheet.max_column + 1))), default=store_source.row_number)
        row = last_value_row + 1
        template_row = store_source.row_number + 1
        other_rows = RegistrySource.objects.filter(store=link.store, sheet_name=sheet.title, link__isnull=False).order_by("row_number")
        same_role = other_rows.filter(link__role=link.role).first()
        if same_role:
            template_row = same_role.row_number
        elif other_rows.exists():
            template_row = other_rows.first().row_number
    _copy_row_style(sheet, min(template_row, sheet.max_row), row)
    key = _make_source_key(link.store.city, sheet.title, f"crm-link-{link.pk}", "привязка")
    source = RegistrySource.objects.create(key=key, store=link.store, link=link, sheet_name=sheet.title, row_number=row, snapshot=[])
    _write_link_row(source, sheet)
    return source


@transaction.atomic
def sync_object_to_workbooks(instance, skip_workbook_ids=()):
    if isinstance(instance, Store):
        city = instance.city
    elif isinstance(instance, CleanerStore):
        city = instance.store.city
    elif isinstance(instance, Cleaner):
        city = None
    else:
        return

    if isinstance(instance, Store):
        sources = RegistrySource.objects.filter(store=instance, link__isnull=True, row_number__isnull=False)
    elif isinstance(instance, CleanerStore):
        sources = RegistrySource.objects.filter(link=instance, row_number__isnull=False)
    else:
        sources = RegistrySource.objects.filter(link__cleaner=instance, row_number__isnull=False)

    workbooks = RegistryWorkbook.objects.select_related("city").all()
    if city:
        workbooks = workbooks.filter(city=city)
    else:
        workbooks = workbooks.filter(city__in=Store.objects.filter(cleaners=instance).values("city_id"))
    workbooks = workbooks.exclude(pk__in=skip_workbook_ids)
    if not sources.exists() and city and isinstance(instance, Store):
        workbooks = RegistryWorkbook.objects.select_related("city").filter(city=city).exclude(pk__in=skip_workbook_ids)
    if not sources.exists() and city and isinstance(instance, CleanerStore) and instance.is_active:
        workbooks = RegistryWorkbook.objects.select_related("city").filter(city=city).exclude(pk__in=skip_workbook_ids)

    for registry_workbook in workbooks:
        locked = RegistryWorkbook.objects.select_for_update().select_related("city").get(pk=registry_workbook.pk)
        workbook = _open_workbook(locked.content)
        try:
            mapped = _write_instance_rows(locked, workbook, instance)
            if not mapped and isinstance(instance, Store):
                _add_store_row(locked, workbook, instance)
            elif not mapped and isinstance(instance, CleanerStore) and instance.is_active:
                _add_link_row(locked, workbook, instance)
            else:
                _save_workbook(locked, workbook)
                continue
            _save_workbook(locked, workbook)
        finally:
            workbook.close()


def _update_crm_from_cell(source, sheet, column):
    if source.link_id and column not in {1, 2, 3, 4, 5, 6, 7, 8}:
        return None
    if not source.link_id and column not in STORE_COLUMNS:
        return None
    if source.link_id:
        return _sync_link_from_cell(source, sheet, column)
    return _sync_store_from_cell(source, sheet, column)


@transaction.atomic
def save_workbook_cell(workbook_id, sheet_name, address, value, revision):
    registry_workbook = RegistryWorkbook.objects.select_for_update().select_related("city").get(pk=workbook_id)
    if int(revision) != registry_workbook.revision:
        raise StaleWorkbookError("Книгу уже изменили в другой вкладке. Обновите страницу и повторите ввод.")
    if len(value) > 10000:
        raise ValidationError("В ячейке не может быть больше 10 000 символов.")
    workbook = _open_workbook(registry_workbook.content)
    try:
        if sheet_name not in workbook.sheetnames:
            raise ValidationError("Лист книги изменился. Обновите страницу.")
        if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*", address or ""):
            raise ValidationError("Не удалось определить адрес ячейки.")
        sheet = workbook[sheet_name]
        cell = sheet[address]
        if cell.row > sheet.max_row or cell.column > sheet.max_column:
            raise ValidationError("Эта ячейка находится за пределами листа.")
        if cell.data_type == "f":
            raise ValidationError("Ячейка содержит формулу, её нельзя перезаписать как текст.")
        for merged in sheet.merged_cells.ranges:
            bounds = CellRange(str(merged))
            if bounds.min_row <= cell.row <= bounds.max_row and bounds.min_col <= cell.column <= bounds.max_col:
                if (cell.row, cell.column) != (bounds.min_row, bounds.min_col):
                    raise ValidationError("Это часть объединённой ячейки. Измените её верхнюю левую ячейку.")
                break

        cell.value = value if value != "" else None
        source = _row_source(registry_workbook, sheet_name, cell.row, lock=True)
        if source is None:
            source = _bind_new_row(registry_workbook, sheet, cell.row)
        changed = _update_crm_from_cell(source, sheet, cell.column) if source and 1 <= cell.column <= 8 else None
        if source:
            _write_instance_rows(registry_workbook, workbook, changed)
        if changed is not None:
            _sync_other_workbooks(changed, registry_workbook.pk)
        _save_workbook(registry_workbook, workbook)
        return {"revision": registry_workbook.revision, "value": _cell_display(sheet[address].value),
                "linked": changed is not None}
    except IntegrityError as error:
        raise ValidationError("Такая роль уже назначена этому сотруднику в магазине.") from error
    finally:
        workbook.close()


def _sync_other_workbooks(instance, current_workbook_id):
    if isinstance(instance, Store):
        city_ids = [instance.city_id]
    elif isinstance(instance, CleanerStore):
        city_ids = [instance.store.city_id]
    elif isinstance(instance, Cleaner):
        city_ids = list(instance.store_links.values_list("store__city_id", flat=True).distinct())
    else:
        return
    other_ids = RegistryWorkbook.objects.filter(city_id__in=city_ids).exclude(pk=current_workbook_id).values_list("pk", flat=True)
    if other_ids:
        sync_object_to_workbooks(instance, skip_workbook_ids=(current_workbook_id,))
