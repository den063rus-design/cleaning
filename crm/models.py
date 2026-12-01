from decimal import Decimal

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
    address = models.CharField("Адрес", max_length=255)
    latitude = models.DecimalField("Широта", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("Долгота", max_digits=9, decimal_places=6, null=True, blank=True)
    opening_hours = models.CharField("График работы магазина", max_length=160, blank=True)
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

    last_name = models.CharField("Фамилия", max_length=100)
    first_name = models.CharField("Имя", max_length=100, blank=True)
    middle_name = models.CharField("Отчество", max_length=100, blank=True)
    phone = models.CharField("Телефон", max_length=40, blank=True)
    photo = models.ImageField("Фотография", upload_to="cleaners/", blank=True)
    note = models.TextField("Примечание", blank=True)
    status = models.CharField("Статус", max_length=12, choices=Status.choices, default=Status.ACTIVE)
    stores = models.ManyToManyField(Store, through="CleanerStore", related_name="cleaners", blank=True, verbose_name="Магазины")

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name = "уборщик"
        verbose_name_plural = "уборщики"

    def __str__(self):
        return " ".join(x for x in [self.last_name, self.first_name, self.middle_name] if x)


class CleanerStore(models.Model):
    cleaner = models.ForeignKey(Cleaner, on_delete=models.PROTECT, related_name="store_links", verbose_name="Уборщик")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="cleaner_links", verbose_name="Магазин")
    start_date = models.DateField("Дата начала", null=True, blank=True)
    end_date = models.DateField("Дата окончания", null=True, blank=True)

    class Meta:
        ordering = ["store__city__name", "store__name"]
        constraints = [models.UniqueConstraint(fields=["cleaner", "store"], name="unique_cleaner_store_link")]
        verbose_name = "привязка уборщика к магазину"
        verbose_name_plural = "привязки уборщиков к магазинам"

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Дата окончания не может быть раньше даты начала."})

    def __str__(self):
        return f"{self.cleaner} — {self.store}"


class ScheduleEntry(models.Model):
    class Status(models.TextChoices):
        WORK = "work", "Работа"
        OFF = "off", "Выходной"

    date = models.DateField("Дата")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="schedule_entries", verbose_name="Магазин")
    cleaner = models.ForeignKey(Cleaner, on_delete=models.PROTECT, related_name="schedule_entries", verbose_name="Уборщик")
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
                    errors["start_time"] = "У этого уборщика уже есть пересекающееся назначение в это время."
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
