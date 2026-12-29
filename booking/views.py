from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views import View
from django.views.generic import DetailView, FormView

from core.models import SiteSettings

from .forms import AvailableTablesForm, ReservationForm
from .models import Reservation
from .services import (
    BookingError,
    cancel_reservation,
    create_reservation,
    get_available_tables,
    update_reservation,
)

NOT_MODIFIABLE_MESSAGE = (
    "Эту бронь нельзя изменить: она неактивна или до начала осталось слишком мало времени."
)


def _is_modifiable(reservation: Reservation, settings: SiteSettings) -> bool:
    """Check whether the reservation can still be changed or cancelled."""
    deadline = timedelta(hours=settings.cancellation_deadline_hours)
    return reservation.is_active and reservation.start_at - timezone.now() >= deadline


class BookingCreateView(LoginRequiredMixin, FormView):
    """Step 1: choose date, time, guests and zone."""

    form_class = AvailableTablesForm
    template_name = "booking/create.html"

    def get_initial(self):
        initial = super().get_initial()
        source = self.request.GET
        keys = ("date", "start_time", "guests", "zone")
        data = {key: source[key] for key in keys if key in source}
        if data:
            form = AvailableTablesForm(data)
            if form.is_valid():
                cleaned = form.cleaned_data
                local_start = timezone.localtime(cleaned["start_at"])
                initial.update(
                    {
                        "date": local_start.date(),
                        "start_time": local_start.strftime("%H:%M"),
                        "guests": cleaned["guests"],
                        "zone": cleaned["zone"],
                    }
                )
        return initial

    def form_valid(self, form):
        cleaned = form.cleaned_data
        local_start = timezone.localtime(cleaned["start_at"])
        params = {
            "date": local_start.date().isoformat(),
            "start_time": local_start.strftime("%H:%M"),
            "guests": cleaned["guests"],
        }
        if cleaned["zone"]:
            params["zone"] = cleaned["zone"].pk
        return redirect(f"{reverse('booking:available')}?{urlencode(params)}")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["settings"] = SiteSettings.load()
        return context


class AvailableTablesView(LoginRequiredMixin, View):
    """Step 2: show available tables and create a reservation."""

    template_name = "booking/available.html"

    def _available_queryset(self, criteria):
        return get_available_tables(
            start_at=criteria["start_at"],
            end_at=criteria["end_at"],
            guests=criteria["guests"],
            zone=criteria["zone"],
        )

    def _render(self, request, criteria_form, criteria, reservation_form, settings):
        available_queryset = self._available_queryset(criteria)
        available_tables = list(available_queryset)
        reservation_form.fields["table"].queryset = available_queryset
        context = {
            "criteria_form": criteria_form,
            "criteria": criteria,
            "available_tables": available_tables,
            "reservation_form": reservation_form,
            "settings": settings,
        }
        return render(request, self.template_name, context)

    def get(self, request):
        settings = SiteSettings.load()
        criteria_form = AvailableTablesForm(request.GET, settings=settings)
        if not criteria_form.is_valid():
            messages.error(
                request,
                "Выберите корректные дату, время и количество гостей.",
            )
            return redirect("booking:create")

        criteria = criteria_form.cleaned_data
        local_start = timezone.localtime(criteria["start_at"])
        reservation_form = ReservationForm(
            initial={
                "date": local_start.date(),
                "start_time": local_start.strftime("%H:%M"),
                "guests": criteria["guests"],
            },
            settings=settings,
        )
        return self._render(
            request,
            criteria_form,
            criteria,
            reservation_form,
            settings,
        )

    def post(self, request):
        settings = SiteSettings.load()
        criteria_form = AvailableTablesForm(request.POST, settings=settings)
        if not criteria_form.is_valid():
            messages.error(
                request,
                "Не удалось проверить параметры бронирования. Попробуйте ещё раз.",
            )
            return redirect("booking:create")

        criteria = criteria_form.cleaned_data
        available_queryset = self._available_queryset(criteria)
        reservation_form = ReservationForm(request.POST, settings=settings)
        reservation_form.fields["table"].queryset = available_queryset

        if reservation_form.is_valid():
            cleaned = reservation_form.cleaned_data
            try:
                reservation = create_reservation(
                    user=request.user,
                    table=cleaned["table"],
                    start_at=cleaned["start_at"],
                    end_at=cleaned["end_at"],
                    guests=cleaned["guests"],
                    comment=cleaned.get("comment", ""),
                    settings=settings,
                )
            except BookingError as error:
                reservation_form.add_error(None, str(error))
            else:
                if reservation.status == Reservation.Status.CONFIRMED:
                    messages.success(request, "Столик успешно забронирован!")
                else:
                    messages.success(
                        request,
                        "Столик забронирован. Бронь ожидает подтверждения менеджером.",
                    )
                return redirect("booking:detail", pk=reservation.pk)

        return self._render(
            request,
            criteria_form,
            criteria,
            reservation_form,
            settings,
        )


class ReservationDetailView(LoginRequiredMixin, DetailView):
    """Details of the user's own reservation."""

    model = Reservation
    template_name = "booking/detail.html"
    context_object_name = "reservation"

    def get_queryset(self):
        return Reservation.objects.filter(user=self.request.user).select_related(
            "table",
            "table__zone",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_modify"] = _is_modifiable(
            self.object,
            SiteSettings.load(),
        )
        return context


class ReservationEditView(LoginRequiredMixin, View):
    """Edit the user's own active reservation."""

    template_name = "booking/edit.html"

    def _get_reservation(self, request, pk):
        return get_object_or_404(
            Reservation.objects.select_related("table", "table__zone"),
            pk=pk,
            user=request.user,
        )

    def get(self, request, pk):
        reservation = self._get_reservation(request, pk)
        if not _is_modifiable(reservation, SiteSettings.load()):
            messages.error(request, NOT_MODIFIABLE_MESSAGE)
            return redirect("booking:detail", pk=reservation.pk)
        form = ReservationForm(instance=reservation)
        return render(
            request,
            self.template_name,
            {"form": form, "reservation": reservation},
        )

    def post(self, request, pk):
        reservation = self._get_reservation(request, pk)
        if not _is_modifiable(reservation, SiteSettings.load()):
            messages.error(request, NOT_MODIFIABLE_MESSAGE)
            return redirect("booking:detail", pk=reservation.pk)

        form = ReservationForm(request.POST, instance=reservation)
        if form.is_valid():
            cleaned = form.cleaned_data
            try:
                update_reservation(
                    reservation,
                    table=cleaned["table"],
                    start_at=cleaned["start_at"],
                    end_at=cleaned["end_at"],
                    guests=cleaned["guests"],
                    comment=cleaned.get("comment", ""),
                )
            except BookingError as error:
                form.add_error(None, str(error))
            else:
                messages.success(request, "Бронь успешно изменена.")
                return redirect("booking:detail", pk=reservation.pk)

        return render(
            request,
            self.template_name,
            {"form": form, "reservation": reservation},
        )


class ReservationCancelView(LoginRequiredMixin, View):
    """Cancel the user's own active reservation via POST."""

    http_method_names = ["post"]

    def post(self, request, pk):
        reservation = get_object_or_404(Reservation, pk=pk, user=request.user)
        try:
            cancel_reservation(reservation)
        except BookingError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Бронь отменена.")
        return redirect("booking:detail", pk=reservation.pk)
