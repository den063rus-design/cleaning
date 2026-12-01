from django import forms
from django.core.exceptions import ValidationError

from .models import AppSetting, Cleaner, CleanerStore, City, ScheduleEntry, Store


class StoreForm(forms.ModelForm):
    class Meta:
        model = Store
        fields = ["city", "name", "address", "latitude", "longitude", "opening_hours", "note", "status"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["city"].queryset = City.objects.filter(is_active=True)
        self.fields["latitude"].widget.attrs.update({"step": "any", "placeholder": "55.3547"})
        self.fields["longitude"].widget.attrs.update({"step": "any", "placeholder": "86.0873"})


class CleanerForm(forms.ModelForm):
    stores = forms.ModelMultipleChoiceField(queryset=Store.objects.none(), required=False, label="Привязанные магазины", widget=forms.SelectMultiple(attrs={"size": 7}))

    class Meta:
        model = Cleaner
        fields = ["last_name", "first_name", "middle_name", "phone", "photo", "note", "status"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, city_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        stores = Store.objects.select_related("city").order_by("city__name", "name", "address")
        self.fields["stores"].queryset = stores
        if self.instance.pk and not self.is_bound:
            self.initial["stores"] = self.instance.stores.values_list("pk", flat=True)

    def save(self, commit=True):
        cleaner = super().save(commit=commit)
        if commit:
            selected = self.cleaned_data["stores"]
            CleanerStore.objects.filter(cleaner=cleaner).exclude(store__in=selected).delete()
            for store in selected:
                CleanerStore.objects.get_or_create(cleaner=cleaner, store=store)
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
        stores = Store.objects.select_related("city").order_by("city__name", "name", "address")
        cleaners = Cleaner.objects.order_by("last_name", "first_name")
        if city_id:
            stores = stores.filter(city_id=city_id)
        self.fields["store"].queryset = stores
        self.fields["cleaner"].queryset = cleaners
        if self.instance.pk:
            if self.instance.store_id and not stores.filter(pk=self.instance.store_id).exists():
                self.fields["store"].queryset = stores | Store.objects.filter(pk=self.instance.store_id)
            if self.instance.cleaner_id and not cleaners.filter(pk=self.instance.cleaner_id).exists():
                self.fields["cleaner"].queryset = cleaners | Cleaner.objects.filter(pk=self.instance.cleaner_id)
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
