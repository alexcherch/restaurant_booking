from datetime import time

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from .models import ContactMessage, GalleryImage, Service, SiteSettings, TeamMember

User = get_user_model()


@pytest.mark.django_db
def test_home_page_renders(client):
    response = client.get(reverse("core:home"))

    assert response.status_code == 200
    content = response.content.decode()
    assert "Столик для особенного вечера" in content
    assert "bootstrap.min.css" in content


@pytest.mark.django_db
class TestSiteSettings:
    def test_load_creates_single_row_with_defaults(self):
        settings = SiteSettings.load()

        assert settings.pk == 1
        assert settings.restaurant_name == "Ресторан"
        assert settings.slot_step_minutes == 30
        assert settings.booking_duration_minutes == 120
        assert SiteSettings.load().pk == settings.pk
        assert SiteSettings.objects.count() == 1

    def test_save_always_uses_single_pk(self):
        SiteSettings.objects.create(pk=42, restaurant_name="Первый")
        SiteSettings.objects.create(pk=99, restaurant_name="Второй")

        assert SiteSettings.objects.count() == 1
        settings = SiteSettings.objects.get()
        assert settings.pk == 1
        assert settings.restaurant_name == "Второй"

    def test_clean_rejects_invalid_working_hours(self):
        settings = SiteSettings(
            working_hours_start=time(23, 0),
            working_hours_end=time(10, 0),
        )

        with pytest.raises(ValidationError) as exc_info:
            settings.full_clean()

        assert "working_hours_end" in exc_info.value.message_dict

    def test_database_constraint_rejects_invalid_working_hours(self):
        settings = SiteSettings.load()

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                SiteSettings.objects.filter(pk=settings.pk).update(
                    working_hours_end=time(9, 0),
                )


@pytest.mark.django_db
class TestContentModels:
    def test_services_are_ordered(self):
        Service.objects.create(title="Второй", description="...", sort_order=2)
        Service.objects.create(title="Первый", description="...", sort_order=1)

        assert list(Service.objects.values_list("title", flat=True)) == ["Первый", "Второй"]

    def test_str_methods(self):
        service = Service(title="Банкеты", description="...")
        member = TeamMember(name="Иван", position="Шеф-повар")
        gallery = GalleryImage(caption="Зал")
        contact_message = ContactMessage(name="Анна", email="anna@example.com", message="Привет")

        assert str(service) == "Банкеты"
        assert str(member) == "Иван — Шеф-повар"
        assert str(gallery) == "Зал"
        assert str(contact_message) == "Анна <anna@example.com>"

    def test_contact_message_mark_processed(self):
        contact_message = ContactMessage.objects.create(
            name="Анна",
            email="anna@example.com",
            message="Хочу забронировать зал.",
        )

        assert not contact_message.is_processed
        assert contact_message.processed_at is None

        contact_message.mark_processed()
        contact_message.refresh_from_db()

        assert contact_message.is_processed
        assert contact_message.processed_at is not None


@pytest.mark.django_db
class TestCoreAdmin:
    @pytest.fixture
    def superuser(self):
        return User.objects.create_superuser(
            email="admin@example.com",
            password="StrongPass123",
        )

    @pytest.mark.parametrize(
        "model_name",
        ["sitesettings", "service", "teammember", "galleryimage", "contactmessage"],
    )
    def test_changelist_pages_open(self, client, superuser, model_name):
        client.force_login(superuser)

        response = client.get(reverse(f"admin:core_{model_name}_changelist"))

        assert response.status_code == 200

    def test_contact_message_action_marks_processed(self, client, superuser):
        contact_message = ContactMessage.objects.create(
            name="Анна",
            email="anna@example.com",
            message="Вопрос по банкету.",
        )
        client.force_login(superuser)

        response = client.post(
            reverse("admin:core_contactmessage_changelist"),
            {
                "action": "mark_as_processed",
                "_selected_action": [str(contact_message.pk)],
            },
        )

        assert response.status_code == 302
        contact_message.refresh_from_db()
        assert contact_message.is_processed
        assert contact_message.processed_at is not None
