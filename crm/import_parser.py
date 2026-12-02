"""Чтение блочного реестра Excel без записи в базу и вывода персональных данных."""

import hashlib
import re
from collections import Counter
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook


LOCATIONS = ("Кемерово", "Томск")
ROLES = {"дмм": "dmm", "тмм": "tmm", "тс": "ts", "дворник": "janitor"}
MAX_UPLOAD = 5 * 1024 * 1024


def text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def normalized(value):
    return " ".join(text(value).casefold().split())


def phone_key(value):
    digits = re.sub(r"\D", "", text(value))
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return digits if len(digits) >= 10 else ""


def source_key(location, sheet, number, suffix="магазин"):
    return hashlib.sha256(f"{location}|{sheet}|{number}|{suffix}".encode()).hexdigest()


def is_person_name(value):
    # Не превращаем записи вроде «ТС за него» и «не нужен» в людей.
    parts = value.strip().split()
    if not 1 <= len(parts) <= 4:
        return False
    word = r"(?:[А-ЯЁA-Z][а-яёa-z]+(?:-[А-ЯЁA-Z]?[а-яёa-z]+)?|[А-ЯЁA-Z]\.)"
    return all(re.fullmatch(word, part) for part in parts)


def parse_workbook(content, location):
    if location not in LOCATIONS:
        raise ValueError("Выберите локацию Кемерово или Томск.")
    if len(content) > MAX_UPLOAD:
        raise ValueError("Размер одного файла не должен превышать 5 МБ.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 30 * 1024 * 1024:
                raise ValueError("Слишком большой объём данных внутри Excel-файла.")
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ValueError("Не удалось прочитать файл. Нужна книга Excel в формате .xlsx размером до 5 МБ.") from exc

    result = {"location": location, "stores": [], "warnings": []}
    seen = set()
    try:
        for sheet in workbook.worksheets:
            if sheet.max_row > 5000 or sheet.max_column > 32:
                raise ValueError("Лист превышает допустимый размер: 5000 строк и 32 столбца.")
            header = [normalized(sheet.cell(1, col).value) for col in (2, 4, 6)]
            if header != ["мм/сотрудник", "адрес/контакт", "смена"]:
                raise ValueError("Не найдены заголовки «мм/сотрудник», «адрес/контакт» и «смена» в первой строке.")
            current = None
            role_counts = Counter()
            for row_number, row in enumerate(sheet.iter_rows(min_row=2, max_col=8), 2):
                values = [text(cell.value) for cell in row]
                if not any(values):
                    continue
                a, name, employment, address_phone, note, mode, fot, extra = values
                label = normalized(a)
                warning = lambda reason: result["warnings"].append({"sheet": sheet.title, "row": row_number, "reason": reason})
                # В выгрузке CRM новые магазины могут не иметь номера источника,
                # а адрес может начинаться не с сокращения «г.» или «ул.».
                unnumbered_store = not label and name.strip() and address_phone.strip()
                if re.fullmatch(r"\d+", label) or unnumbered_store:
                    current = None
                    role_counts = Counter()
                    if not name.strip() and not address_phone.strip():
                        warning("Пустой номерной блок: магазин не будет создан.")
                        continue
                    identity = label or "без номера:" + normalized(name) + "|" + normalized(address_phone)
                    key = source_key(location, sheet.title, identity)
                    if key in seen:
                        warning("Повтор номера магазина в одном листе: блок пропущен.")
                        continue
                    seen.add(key)
                    review = []
                    if not label:
                        review.append("Не указан номер источника; блок распознан по названию и адресу.")
                    if not name.strip():
                        review.append("Не указано название магазина.")
                    if not address_phone.strip():
                        review.append("Не указан адрес магазина.")
                    if not mode.strip():
                        review.append("Не указан режим уборки.")
                    elif not re.fullmatch(r"\s*\d+\s*/\s*\d+[, ]+\d+(?:[.,]\d+)?\s*(?:ч|часа|часов|час)\s*", mode, re.I):
                        review.append("Режим уборки сохранён как исходный текст; проверьте формат.")
                    if fot:
                        review.append("Значение ФОТ сохранено без расчётов; смысл и период не уточнены.")
                    current = {"key": key, "identity": identity, "sheet": sheet.title, "row": row_number, "number": label,
                               "name": name.strip(), "address": address_phone, "cleaning_mode": mode,
                               "source_fot": fot, "note": "\n".join(v for v in (note, extra) if v),
                               "review": review, "people": [], "raw": values}
                    result["stores"].append(current)
                elif label in ROLES:
                    if current is None:
                        if any(values[1:]):
                            warning("Запись роли вне распознанного магазина: требуется ручная проверка.")
                        continue
                    role = ROLES[label]
                    role_counts[role] += 1
                    if not any(values[1:]):
                        continue
                    review = []
                    notes = [note] if note else []
                    if extra:
                        notes.append("Дополнительно (H): " + extra)
                    person_name = name.strip()
                    if person_name and not is_person_name(person_name):
                        notes.insert(0, "Исходная запись в графе имени: " + name)
                        person_name = ""
                        review.append("В графе имени неоднозначный текст. Человек автоматически не создаётся.")
                    if not person_name:
                        review.append("Имя не указано; сохранится незаполненная позиция.")
                    phone = address_phone
                    phone_cell = row[3]
                    if isinstance(phone_cell.value, (int, float)) and re.fullmatch(r"0+", phone_cell.number_format or ""):
                        phone = phone.zfill(len(phone_cell.number_format))
                    if not phone:
                        review.append("Телефон не указан.")
                    elif not phone_key(phone):
                        review.append("Проверьте формат телефона.")
                    employment_value = {"оф": "official", "оф.": "official", "неоф": "unofficial", "неоф.": "unofficial", "гпх": "gph"}.get(normalized(employment), "unknown")
                    if employment and employment_value == "unknown":
                        notes.append("Исходное трудоустройство (C): " + employment)
                        review.append("Тип трудоустройства требует уточнения.")
                    if mode:
                        review.append("Проверьте индивидуальный режим из столбца F.")
                    if fot:
                        notes.append("Исходное значение G: " + fot)
                        review.append("Значение G в строке сотрудника сохранено без расчётов.")
                    if not person_name and phone:
                        notes.append("Контакт незаполненной позиции: " + phone)
                    current["people"].append({"key": source_key(location, sheet.title, current["identity"], f"{role}:{role_counts[role]}"),
                                              "sheet": sheet.title, "row": row_number, "role": role, "name": person_name,
                                              "phone": phone, "employment": employment_value, "individual_schedule": mode,
                                              "note": "\n".join(notes), "review": review, "raw": values})
                elif not label and not name and not address_phone and current and current["people"]:
                    person = current["people"][-1]
                    additions = [f"Строка {row_number}, {column}: {value}" for column, value in zip("ABCDEFGH", values) if value]
                    person["note"] = "\n".join([person["note"], *additions]).strip()
                    person["review"].append(f"Проверьте продолжение примечания из строки {row_number}.")
                else:
                    warning("Строка вне структуры блоков: не импортируется как магазин или сотрудник.")
                    if name:
                        current = None
                if any(cell.data_type == "f" for cell in row):
                    warning("Обнаружена формула: сохранён исходный текст, вычисления не выполнялись.")
                    if current:
                        current["review"].append("В блоке есть формула Excel; проверьте исходные данные.")
    finally:
        workbook.close()
    return result
