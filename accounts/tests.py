import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password

from .forms import UserCreationForm

User = get_user_model()


@pytest.mark.django_db
class TestUserManager:
    def test_create_user_normalizes_email_and_hashes_password(self):
        user = User.objects.create_user(
            email="  Guest@Example.COM ",
            password="StrongPass123",
            first_name="Иван",
        )

        assert user.email == "guest@example.com"
        assert user.check_password("StrongPass123")
        assert not user.is_staff
        assert not user.is_superuser
        assert str(user) == "guest@example.com"

    def test_create_user_requires_email(self):
        with pytest.raises(ValueError, match="Email обязателен"):
            User.objects.create_user(email="", password="StrongPass123")

    def test_create_user_without_password_sets_unusable_password(self):
        user = User.objects.create_user(email="nopass@example.com")

        assert not user.has_usable_password()

    def test_create_superuser_sets_flags(self):
        user = User.objects.create_superuser(
            email="admin@example.com",
            password="StrongPass123",
        )

        assert user.is_staff
        assert user.is_superuser
        assert user.is_active
        assert check_password("StrongPass123", user.password)

    def test_display_name_prefers_full_name(self):
        user = User(email="guest@example.com", first_name="Анна", last_name="Петрова")

        assert user.display_name == "Анна Петрова"
        assert User(email="guest@example.com").display_name == "guest@example.com"


@pytest.mark.django_db
class TestUserCreationForm:
    def test_form_creates_user_with_hashed_password(self):
        form = UserCreationForm(
            {
                "email": "Guest@Example.com",
                "first_name": "Иван",
                "phone": "+79990000000",
                "password1": "StrongPass123",
                "password2": "StrongPass123",
            }
        )

        assert form.is_valid(), form.errors
        user = form.save()

        assert user.email == "guest@example.com"
        assert user.check_password("StrongPass123")

    def test_form_rejects_mismatched_passwords(self):
        form = UserCreationForm(
            {
                "email": "guest@example.com",
                "password1": "StrongPass123",
                "password2": "AnotherPass123",
            }
        )

        assert not form.is_valid()
        assert "password2" in form.errors
