from django import forms
from django.core.exceptions import ValidationError

from .import_parser import MAX_UPLOAD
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
    class Meta:
        model = CleanerStore
        fields = ["cleaner", "role", "employment", "individual_schedule", "note"]
        widgets = {"individual_schedule": forms.Textarea(attrs={"rows": 2}), "note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cleaner"].queryset = Cleaner.objects.order_by("display_name")
        self.fields["cleaner"].label = "Сотрудник"
        self.fields["cleaner"].required = True
        self.fields["cleaner"].empty_label = "Выберите сотрудника"
