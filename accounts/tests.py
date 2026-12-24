import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.urls import reverse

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


@pytest.mark.django_db
class TestAuthViews:
    def test_register_page_renders(self, client):
        response = client.get(reverse("accounts:register"))

        assert response.status_code == 200
        assert "accounts/register.html" in [t.name for t in response.templates]

    def test_register_creates_and_logs_in_user(self, client):
        response = client.post(
            reverse("accounts:register"),
            {
                "email": "New@Example.com",
                "first_name": "Анна",
                "last_name": "Петрова",
                "phone": "+79991234567",
                "password1": "StrongPass123",
                "password2": "StrongPass123",
            },
        )

        assert response.status_code == 302
        assert response.url == reverse("accounts:profile")
        user = User.objects.get(email="new@example.com")
        assert user.check_password("StrongPass123")
        assert client.session["_auth_user_id"] == str(user.pk)

    def test_login_by_email(self, client):
        user = User.objects.create_user(email="guest@example.com", password="StrongPass123")

        response = client.post(
            reverse("accounts:login"),
            {"username": "guest@example.com", "password": "StrongPass123"},
        )

        assert response.status_code == 302
        assert response.url == reverse("accounts:profile")
        assert client.session["_auth_user_id"] == str(user.pk)

    def test_login_rejects_wrong_password(self, client):
        User.objects.create_user(email="guest@example.com", password="StrongPass123")

        response = client.post(
            reverse("accounts:login"),
            {"username": "guest@example.com", "password": "wrong"},
        )

        assert response.status_code == 200
        assert "_auth_user_id" not in client.session

    def test_profile_requires_login(self, client):
        response = client.get(reverse("accounts:profile"))

        assert response.status_code == 302
        assert reverse("accounts:login") in response.url

    def test_profile_update(self, client):
        user = User.objects.create_user(email="guest@example.com", password="StrongPass123")
        client.force_login(user)

        response = client.post(
            reverse("accounts:profile"),
            {"first_name": "Анна", "last_name": "Петрова", "phone": "+79991234567"},
        )

        assert response.status_code == 302
        user.refresh_from_db()
        assert user.first_name == "Анна"
        assert user.last_name == "Петрова"
        assert user.phone == "+79991234567"

    def test_password_change(self, client):
        user = User.objects.create_user(email="guest@example.com", password="StrongPass123")
        client.force_login(user)

        response = client.post(
            reverse("accounts:password_change"),
            {
                "old_password": "StrongPass123",
                "new_password1": "NewStrongPass456",
                "new_password2": "NewStrongPass456",
            },
        )

        assert response.status_code == 302
        user.refresh_from_db()
        assert user.check_password("NewStrongPass456")

    def test_logout(self, client):
        user = User.objects.create_user(email="guest@example.com", password="StrongPass123")
        client.force_login(user)

        response = client.post(reverse("accounts:logout"))

        assert response.status_code == 302
        assert "_auth_user_id" not in client.session
