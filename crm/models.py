from decimal import Decimal
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class City(models.Model):
    name = models.CharField("Название", max_length=100, unique=True)
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "город"
        verbose_name_plural = "города"

    def __str__(self):
        return self.name


class Store(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Активный"
        ARCHIVED = "archived", "Архивный"

    city = models.ForeignKey(City, on_delete=models.PROTECT, related_name="stores", verbose_name="Город")
    name = models.CharField("Название или номер", max_length=160, blank=True)
    address = models.CharField("Адрес", max_length=255, blank=True)
    source_number = models.CharField("Номер в источнике", max_length=40, blank=True)
    cleaning_mode = models.TextField("Режим уборки", blank=True)
    source_fot = models.TextField("Исходное значение ФОТ из Excel", blank=True)
    review_notes = models.TextField("Требует проверки", blank=True)
    latitude = models.DecimalField("Широта", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("Долгота", max_digits=9, decimal_places=6, null=True, blank=True)
    opening_hours = models.CharField("График работы магазина", max_length=160, blank=True)
    needs_janitor = models.BooleanField("Нужен дворник", default=False)
    note = models.TextField("Примечание", blank=True)
    status = models.CharField("Статус", max_length=12, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["city__name", "name", "address"]
        verbose_name = "магазин"
        verbose_name_plural = "магазины"

    def __str__(self):
        return f"{self.name} — {self.address}" if self.name else self.address

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None


class Cleaner(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Активный"
        ARCHIVED = "archived", "Архивный"

    display_name = models.CharField("ФИО", max_length=255)
    phone = models.CharField("Телефон", max_length=40, blank=True)
    note = models.TextField("Примечание", blank=True)
    status = models.CharField("Статус", max_length=12, choices=Status.choices, default=Status.ACTIVE)
    is_cleaner = models.BooleanField("Доступен в расписании ТС", default=True)
    stores = models.ManyToManyField(Store, through="CleanerStore", related_name="cleaners", blank=True, verbose_name="Магазины")

    class Meta:
        ordering = ["display_name"]
        verbose_name = "ТС"
        verbose_name_plural = "ТС"

    def __str__(self):
        return self.display_name

    def clean(self):
        if not self.display_name.strip():
            raise ValidationError("Укажите ФИО сотрудника.")


class CleanerStore(models.Model):
    class Role(models.TextChoices):
        DMM = "dmm", "ДММ"
        TMM = "tmm", "ТММ"
        TS = "ts", "ТС"
        JANITOR = "janitor", "Дворник"

    class Employment(models.TextChoices):
        UNKNOWN = "unknown", "Не указано"
        OFFICIAL = "official", "Официально"
        GPH = "gph", "ГПХ"
        UNOFFICIAL = "unofficial", "Неофициально"

    cleaner = models.ForeignKey(Cleaner, on_delete=models.PROTECT, related_name="store_links", verbose_name="Сотрудник", null=True, blank=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="cleaner_links", verbose_name="Магазин")
    role = models.CharField("Роль", max_length=12, choices=Role.choices, default=Role.TS)
    employment = models.CharField("Трудоустройство", max_length=12, choices=Employment.choices, default=Employment.UNKNOWN)
    individual_schedule = models.TextField("Индивидуальный режим", blank=True)
    note = models.TextField("Примечание к работе в магазине", blank=True)
    review_notes = models.TextField("Требует проверки", blank=True)
    is_active = models.BooleanField("Действующая привязка", default=True)
    start_date = models.DateField("Дата начала", null=True, blank=True)
    end_date = models.DateField("Дата окончания", null=True, blank=True)

    class Meta:
        ordering = ["store__city__name", "store__name"]
        constraints = [models.UniqueConstraint(fields=["cleaner", "store", "role"], name="unique_person_store_role")]
        verbose_name = "привязка ТС к магазину"
        verbose_name_plural = "привязки ТС к магазинам"

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Дата окончания не может быть раньше даты начала."})

    def __str__(self):
        return f"{self.cleaner or 'Не назначен'} — {self.store} ({self.get_role_display()})"


class RegistryImport(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="Администратор")
    created_at = models.DateTimeField("Загружен", auto_now_add=True)
    applied_at = models.DateTimeField("Подтверждён", null=True, blank=True)
    data = models.JSONField("Предварительный разбор", default=dict)
    result = models.JSONField("Результат", default=dict)

    class Meta:
        verbose_name = "предварительный импорт"
        verbose_name_plural = "предварительные импорты"


class RegistrySource(models.Model):
    key = models.CharField("Ключ строки источника", max_length=64, unique=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, verbose_name="Магазин")
    link = models.ForeignKey(CleanerStore, on_delete=models.PROTECT, null=True, blank=True, verbose_name="Привязка")
    sheet_name = models.CharField("Лист книги Excel", max_length=255, blank=True)
    row_number = models.PositiveIntegerField("Номер строки Excel", null=True, blank=True)
    snapshot = models.JSONField("Исходные значения", default=dict)

    class Meta:
        verbose_name = "связь со строкой Excel"
        verbose_name_plural = "связи со строками Excel"


class RegistryWorkbook(models.Model):
    city = models.OneToOneField(City, on_delete=models.PROTECT, related_name="registry_workbook", verbose_name="Город")
    original_name = models.CharField("Имя исходного файла", max_length=255)
    sheet_name = models.CharField("Активный лист", max_length=255)
    content = models.BinaryField("Содержимое книги Excel")
    revision = models.PositiveBigIntegerField("Версия книги", default=1)
    updated_at = models.DateTimeField("Последнее изменение", auto_now=True)

    class Meta:
        ordering = ["city__name"]
        verbose_name = "книга Excel реестра"
        verbose_name_plural = "книги Excel реестра"

    def __str__(self):
        return f"{self.city}: {self.original_name}"


class ScheduleEntry(models.Model):
    class Status(models.TextChoices):
        WORK = "work", "Работа"
        OFF = "off", "Выходной"

    date = models.DateField("Дата")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="schedule_entries", verbose_name="Магазин")
    cleaner = models.ForeignKey(Cleaner, on_delete=models.PROTECT, related_name="schedule_entries", verbose_name="ТС")
    status = models.CharField("Статус", max_length=8, choices=Status.choices, default=Status.WORK)
    start_time = models.TimeField("Начало", null=True, blank=True)
    end_time = models.TimeField("Окончание", null=True, blank=True)
    comment = models.CharField("Комментарий", max_length=255, blank=True)

    class Meta:
        ordering = ["date", "start_time", "store__name"]
        constraints = [models.UniqueConstraint(fields=["date", "store", "cleaner"], name="unique_cleaner_store_day")]
        verbose_name = "назначение в расписании"
        verbose_name_plural = "назначения в расписании"

    def clean(self):
        errors = {}
        if self.status == self.Status.WORK:
            if not self.start_time or not self.end_time:
                errors["start_time"] = "Для рабочего назначения укажите время начала и окончания."
            elif self.end_time <= self.start_time:
                errors["end_time"] = "Время окончания должно быть позже времени начала."
            elif self.date and self.cleaner_id:
                overlapping = ScheduleEntry.objects.filter(
                    cleaner_id=self.cleaner_id,
                    date=self.date,
                    status=self.Status.WORK,
                    start_time__lt=self.end_time,
                    end_time__gt=self.start_time,
                ).exclude(pk=self.pk)
                if overlapping.exists():
                    errors["start_time"] = "У этого сотрудника уже есть пересекающееся назначение в это время."
        elif self.status == self.Status.OFF:
            self.start_time = self.end_time = None
        if errors:
            raise ValidationError(errors)

    @property
    def duration_hours(self):
        if self.status != self.Status.WORK or not self.start_time or not self.end_time:
            return Decimal("0")
        start = self.start_time.hour * 60 + self.start_time.minute
        end = self.end_time.hour * 60 + self.end_time.minute
        return Decimal(end - start) / Decimal(60)

    def __str__(self):
        return f"{self.date:%d.%m.%Y}: {self.cleaner} — {self.store}"


class AppSetting(models.Model):
    yandex_maps_api_key = models.CharField("Ключ JavaScript API Яндекс.Карт", max_length=255, blank=True)

    class Meta:
        verbose_name = "настройка приложения"
        verbose_name_plural = "настройки приложения"

    def __str__(self):
        return "Настройки приложения"

    @classmethod
    def get_solo(cls):
        setting, _ = cls.objects.get_or_create(pk=1)
        return setting
