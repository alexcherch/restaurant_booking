from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, UpdateView

from core.models import SiteSettings

from .forms import (
    EmailAuthenticationForm,
    ProfileForm,
    StyledPasswordChangeForm,
    UserCreationForm,
)
from .models import User


class RegisterView(CreateView):
    """Registration of a new client with automatic login."""

    form_class = UserCreationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:profile")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:profile")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        messages.success(self.request, "Аккаунт создан. Добро пожаловать!")
        return response


class UserLoginView(LoginView):
    """Login by email and password."""

    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Вы вошли в аккаунт.")
        return response


class ProfileView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    """Client profile: view and edit personal data."""

    model = User
    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Профиль обновлён."

    def get_object(self, queryset=None):
        return self.request.user

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        reservations = list(
            self.request.user.reservations.select_related(
                "table",
                "table__zone",
            ).order_by("-start_at")
        )
        settings = SiteSettings.load()
        cutoff = timezone.now() + timedelta(hours=settings.cancellation_deadline_hours)
        context["reservations"] = reservations
        context["can_modify_ids"] = {
            reservation.pk
            for reservation in reservations
            if reservation.is_active and reservation.start_at >= cutoff
        }
        return context


class UserPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    """Change the password of the logged-in user."""

    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Пароль успешно изменён.")
        return response
