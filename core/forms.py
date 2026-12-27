from django import forms

from .models import ContactMessage


class BootstrapFormMixin:
    """Add Bootstrap 5 classes to form widgets automatically."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.HiddenInput):
                continue
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                css_class = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css_class = "form-select"
            else:
                css_class = "form-control"
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css_class}".strip()


class ContactForm(BootstrapFormMixin, forms.ModelForm):
    """Public feedback form with a hidden honeypot field."""

    website = forms.CharField(
        required=False,
        label="",
        widget=forms.HiddenInput,
    )

    class Meta:
        model = ContactMessage
        fields = ("name", "email", "phone", "message")
        widgets = {
            "message": forms.Textarea(attrs={"rows": 5, "placeholder": "Ваш вопрос или пожелание"}),
            "phone": forms.TextInput(attrs={"placeholder": "+7 999 000-00-00"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("website"):
            raise forms.ValidationError("Сообщение не отправлено: проверка не пройдена.")
        return cleaned_data
