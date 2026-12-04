from django import forms
from django.core.exceptions import ValidationError

from .import_parser import LOCATIONS, MAX_UPLOAD
from .models import City


class RegistryWorkbookUploadForm(forms.Form):
    city = forms.ModelChoiceField(
        label="Город",
        queryset=City.objects.filter(name__in=LOCATIONS, is_active=True),
    )
    file = forms.FileField(label="Файл Excel (.xlsx)")

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith(".xlsx"):
            raise ValidationError("Выберите книгу Excel в формате .xlsx.")
        if uploaded.size > MAX_UPLOAD:
            raise ValidationError("Размер книги не должен превышать 5 МБ.")
        return uploaded
