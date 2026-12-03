from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import AppSetting, Cleaner, CleanerStore, City, ScheduleEntry, Store


class StoreForm(forms.ModelForm):
    coordinates = forms.CharField(
        label="Гео-точка магазина (широта, долгота)",
        required=False,
        help_text="Введите широту и долготу через запятую, например: 55.354700, 86.087300.",
    )

    class Meta:
        model = Store
        fields = ["city", "name", "address", "latitude", "longitude", "opening_hours", "needs_janitor", "cleaning_mode", "source_fot", "note", "status"]
        widgets = {
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "note": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["city"].queryset = City.objects.filter(is_active=True)
        self.order_fields(["city", "name", "address", "coordinates", "latitude", "longitude", "opening_hours", "needs_janitor", "cleaning_mode", "source_fot", "note", "status"])
        self.fields["needs_janitor"].help_text = "В карточке магазина будет отдельная строка дворника, даже если сотрудник ещё не назначен."
        if self.instance.pk and self.instance.latitude is not None and self.instance.longitude is not None:
            self.initial["coordinates"] = f"{self.instance.latitude}, {self.instance.longitude}"

    def clean(self):
        cleaned = super().clean()
        if "coordinates" not in cleaned:
            return cleaned
        raw_coordinates = cleaned["coordinates"].strip()
        if not raw_coordinates:
            cleaned["latitude"] = None
            cleaned["longitude"] = None
            return cleaned
        parts = [part.strip() for part in raw_coordinates.split(",")]
        if len(parts) != 2:
            self.add_error("coordinates", "Введите две координаты через запятую: широта, долгота.")
            return cleaned
        try:
            latitude, longitude = (Decimal(part.replace(" ", "")) for part in parts)
        except InvalidOperation:
            self.add_error("coordinates", "Координаты должны содержать числа с десятичной точкой.")
            return cleaned
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            self.add_error("coordinates", "Широта должна быть от −90 до 90, долгота — от −180 до 180.")
            return cleaned
        cleaned["latitude"] = latitude
        cleaned["longitude"] = longitude
        return cleaned


class CleanerForm(forms.ModelForm):
    stores = forms.ModelMultipleChoiceField(queryset=Store.objects.none(), required=False, label="Привязанные магазины", widget=forms.SelectMultiple(attrs={"size": 7}))

    class Meta:
        model = Cleaner
        fields = ["display_name", "phone", "note", "status"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, city_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        stores = Store.objects.filter(status=Store.Status.ACTIVE).select_related("city").order_by("city__name", "name", "address")
        self.fields["stores"].queryset = stores
        if self.instance.pk and not self.is_bound:
            self.initial["stores"] = self.instance.store_links.filter(role=CleanerStore.Role.TS, is_active=True, store__status=Store.Status.ACTIVE).values_list("store_id", flat=True)

    @transaction.atomic
    def save(self, commit=True):
        cleaner = super().save(commit=commit)
        if commit:
            selected = self.cleaned_data["stores"]
            CleanerStore.objects.filter(cleaner=cleaner, role=CleanerStore.Role.TS, is_active=True, store__status=Store.Status.ACTIVE).exclude(store__in=selected).update(is_active=False, end_date=timezone.localdate())
            for store in selected:
                link, created = CleanerStore.objects.get_or_create(cleaner=cleaner, store=store, role=CleanerStore.Role.TS)
                if not link.is_active:
                    link.is_active, link.end_date = True, None
                    link.save(update_fields=["is_active", "end_date"])
        return cleaner


class ScheduleForm(forms.ModelForm):
    class Meta:
        model = ScheduleEntry
        fields = ["date", "store", "cleaner", "status", "start_time", "end_time", "comment"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "comment": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, city_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        stores = Store.objects.filter(status=Store.Status.ACTIVE).select_related("city").order_by("city__name", "name", "address")
        cleaners = Cleaner.objects.filter(is_cleaner=True, status=Cleaner.Status.ACTIVE).order_by("display_name")
        if city_id:
            stores = stores.filter(city_id=city_id)
        self.fields["store"].queryset = stores
        selected_store_id = self.data.get(self.add_prefix("store")) if self.is_bound else self.instance.store_id
        if selected_store_id and str(selected_store_id).isdigit():
            cleaners = cleaners.filter(store_links__store_id=selected_store_id, store_links__store__status=Store.Status.ACTIVE, store_links__is_active=True, store_links__role=CleanerStore.Role.TS).distinct()
        else:
            cleaners = Cleaner.objects.none()
        self.fields["cleaner"].queryset = cleaners
        self.fields["cleaner"].empty_label = "Сначала выберите магазин"
        if self.instance.pk:
            if self.instance.store_id and not stores.filter(pk=self.instance.store_id).exists():
                self.fields["store"].queryset = stores | Store.objects.filter(pk=self.instance.store_id)
            if self.instance.cleaner_id and not self.fields["cleaner"].queryset.filter(pk=self.instance.cleaner_id).exists():
                self.fields["cleaner"].queryset = self.fields["cleaner"].queryset | Cleaner.objects.filter(pk=self.instance.cleaner_id)
        self.fields["start_time"].required = False
        self.fields["end_time"].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("status") == ScheduleEntry.Status.OFF:
            cleaned["start_time"] = cleaned["end_time"] = None
        return cleaned


class AppSettingForm(forms.ModelForm):
    class Meta:
        model = AppSetting
        fields = ["yandex_maps_api_key"]
        widgets = {"yandex_maps_api_key": forms.PasswordInput(render_value=True, attrs={"autocomplete": "new-password"})}
