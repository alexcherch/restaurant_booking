from datetime import time

from django import forms
from django.utils import timezone

from core.forms import BootstrapFormMixin
from core.models import SiteSettings

from .models import Reservation, Table, Zone
from .services import (
    BookingError,
    build_reservation_interval,
    get_time_slots,
    validate_reservation_interval,
)


def time_choices(settings: SiteSettings) -> list[tuple[str, str]]:
    """Format available start times as choices for a select field."""
    return [(slot.strftime("%H:%M"), slot.strftime("%H:%M")) for slot in get_time_slots(settings)]


class AvailableTablesForm(BootstrapFormMixin, forms.Form):
    """Step 1: choose date, time, guests and zone to see available tables."""

    date = forms.DateField(
        label="Дата",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    start_time = forms.ChoiceField(label="Время", choices=())
    guests = forms.IntegerField(
        label="Гостей",
        min_value=1,
        initial=2,
        widget=forms.NumberInput(attrs={"min": 1}),
    )
    zone = forms.ModelChoiceField(
        label="Зона",
        queryset=Zone.objects.none(),
        required=False,
        empty_label="Любая зона",
    )

    def __init__(self, *args, **kwargs):
        self.settings = kwargs.pop("settings", None) or SiteSettings.load()
        super().__init__(*args, **kwargs)
        self.fields["start_time"].choices = time_choices(self.settings)
        self.fields["zone"].queryset = Zone.objects.filter(is_active=True)
        if not self.is_bound and not self.fields["date"].initial:
            self.fields["date"].initial = timezone.localdate()

    def clean(self):
        cleaned_data = super().clean()
        date = cleaned_data.get("date")
        start_time_value = cleaned_data.get("start_time")
        if date and start_time_value:
            try:
                start_at, end_at = build_reservation_interval(
                    date,
                    time.fromisoformat(start_time_value),
                    self.settings,
                )
                validate_reservation_interval(start_at, end_at, self.settings)
            except BookingError as error:
                self.add_error("start_time", str(error))
            else:
                cleaned_data["start_at"] = start_at
                cleaned_data["end_at"] = end_at
        return cleaned_data


class ReservationForm(BootstrapFormMixin, forms.ModelForm):
    """Create or edit a reservation for a chosen table and time."""

    date = forms.DateField(
        label="Дата",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    start_time = forms.ChoiceField(label="Время", choices=())
    table = forms.ModelChoiceField(
        label="Столик",
        queryset=Table.objects.none(),
        empty_label="Выберите столик",
    )

    field_order = ["date", "start_time", "guests", "table", "comment"]

    class Meta:
        model = Reservation
        fields = ("table", "guests", "comment")
        widgets = {
            "comment": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Пожелания к бронированию"},
            ),
        }
        labels = {
            "guests": "Гостей",
            "comment": "Комментарий",
        }

    def __init__(self, *args, **kwargs):
        self.settings = kwargs.pop("settings", None) or SiteSettings.load()
        super().__init__(*args, **kwargs)
        self.fields["start_time"].choices = time_choices(self.settings)
        self.fields["table"].queryset = (
            Table.objects.filter(is_active=True, zone__is_active=True)
            .select_related("zone")
            .order_by("zone__sort_order", "zone__name", "number")
        )
        if self.instance.pk:
            local_start = timezone.localtime(self.instance.start_at)
            self.fields["date"].initial = local_start.date()
            self.fields["start_time"].initial = local_start.strftime("%H:%M")

    def clean(self):
        cleaned_data = super().clean()
        date = cleaned_data.get("date")
        start_time_value = cleaned_data.get("start_time")
        if date and start_time_value:
            try:
                start_at, end_at = build_reservation_interval(
                    date,
                    time.fromisoformat(start_time_value),
                    self.settings,
                )
                validate_reservation_interval(start_at, end_at, self.settings)
            except BookingError as error:
                self.add_error("start_time", str(error))
            else:
                cleaned_data["start_at"] = start_at
                cleaned_data["end_at"] = end_at
                self.instance.start_at = start_at
                self.instance.end_at = end_at
        return cleaned_data
