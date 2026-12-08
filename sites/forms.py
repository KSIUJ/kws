from django import forms
from django.conf import settings
from django.template.defaultfilters import filesizeformat

from .models import Site


class SiteForm(forms.ModelForm):
    class Meta:
        model = Site
        fields = ("slug",)


class UploadForm(forms.Form):
    archive = forms.FileField(
        label="Archiwum ZIP",
        help_text="Zawartość zbudowanej strony (np. katalogu dist/) z index.html.",
        widget=forms.ClearableFileInput(attrs={"accept": ".zip,application/zip"}),
    )

    def clean_archive(self):
        archive = self.cleaned_data["archive"]
        if not archive.name.lower().endswith(".zip"):
            raise forms.ValidationError("Wgraj plik .zip.")
        if archive.size > settings.KWS_MAX_UPLOAD_BYTES:
            raise forms.ValidationError(
                f"Plik jest za duży (limit {filesizeformat(settings.KWS_MAX_UPLOAD_BYTES)})."
            )
        return archive
