from django import forms
from django.core.exceptions import ValidationError

from .import_parser import MAX_UPLOAD, normalized, phone_key
from .models import Cleaner, CleanerStore


class RegistryUploadForm(forms.Form):
    kemerovo = forms.FileField(label="Кемерово Клининг.xlsx · локация Кемерово", required=False)
    tomsk = forms.FileField(label="Томск Клининг.xlsx · локация Томск", required=False)

    def clean(self):
        values = super().clean()
        if not any(values.values()):
            raise ValidationError("Выберите хотя бы один Excel-файл.")
        for file in values.values():
            if file and (not file.name.lower().endswith(".xlsx") or file.size > MAX_UPLOAD):
                raise ValidationError("Нужны файлы .xlsx размером не более 5 МБ каждый.")
        return values


class RegistryLinkForm(forms.ModelForm):
    new_name = forms.CharField(label="Или ФИО / имя нового сотрудника", max_length=255, required=False)
    new_phone = forms.CharField(label="Телефон нового сотрудника", max_length=40, required=False)
    separate_person = forms.BooleanField(label="Подтверждаю: совпадения проверены, это отдельный человек", required=False)

    class Meta:
        model = CleanerStore
        fields = ["cleaner", "role", "employment", "individual_schedule", "note"]
        widgets = {"individual_schedule": forms.Textarea(attrs={"rows": 2}), "note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cleaner"].queryset = Cleaner.objects.order_by("display_name", "last_name", "first_name")
        self.fields["cleaner"].label = "Существующий сотрудник"
        self.fields["cleaner"].empty_label = "Не назначен / создать нового ниже"

    def clean(self):
        values = super().clean()
        if values.get("cleaner") and values.get("new_name"):
            raise ValidationError("Выберите существующего сотрудника или введите нового.")
        if values.get("new_phone") and not values.get("new_name"):
            raise ValidationError("Для нового сотрудника укажите имя.")
        if values.get("new_name") and not values.get("separate_person"):
            matches = [p for p in Cleaner.objects.all() if normalized(str(p)) == normalized(values["new_name"]) or (
                phone_key(values.get("new_phone")) and phone_key(p.phone) == phone_key(values["new_phone"]))]
            if matches:
                raise ValidationError("Есть совпадения по имени или телефону. Выберите человека из списка существующих либо подтвердите создание отдельной карточки.")
        return values
