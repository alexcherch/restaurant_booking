from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin

from .models import User


class UserCreationForm(BootstrapFormMixin, forms.ModelForm):
    """Form for creating a user with email and password confirmation."""

    password1 = forms.CharField(
        label="Пароль",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Подтверждение пароля",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "phone")

    def clean_email(self) -> str:
        return self.cleaned_data["email"].strip().lower()

    def clean_password2(self) -> str:
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError("Пароли не совпадают.")
        return password2

    def _post_clean(self) -> None:
        super()._post_clean()
        password = self.cleaned_data.get("password2")
        if password:
            try:
                password_validation.validate_password(password, self.instance)
            except ValidationError as error:
                self.add_error("password2", error)

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class EmailAuthenticationForm(BootstrapFormMixin, AuthenticationForm):
    """Login form using email instead of username."""

    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )


class ProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Form for editing the client's own profile."""

    class Meta:
        model = User
        fields = ("first_name", "last_name", "phone")
        widgets = {
            "phone": forms.TextInput(attrs={"placeholder": "+7 999 000-00-00"}),
        }


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    """Password change form with Bootstrap classes."""
