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
def test_home_page_shows_settings_and_active_services(client):
    settings = SiteSettings.load()
    settings.restaurant_name = "Тестовый ресторан"
    settings.save()
    Service.objects.create(title="Банкеты", description="Проведём праздник", is_active=True)
    Service.objects.create(title="Скрытая услуга", description="...", is_active=False)

    response = client.get(reverse("core:home"))
    content = response.content.decode()

    assert response.status_code == 200
    assert "Тестовый ресторан" in content
    assert "Банкеты" in content
    assert "Проведём праздник" in content
    assert "Скрытая услуга" not in content
    assert 'name="message"' in content


@pytest.mark.django_db
def test_about_page_shows_content_team_and_gallery(client):
    settings = SiteSettings.load()
    settings.about_history = "История нашего ресторана"
    settings.mission = "Наша миссия"
    settings.values = "Наши ценности"
    settings.save()
    TeamMember.objects.create(
        name="Иван Петров",
        position="Шеф-повар",
        bio="Готовит с 2005 года",
        is_active=True,
    )
    TeamMember.objects.create(name="Скрытый сотрудник", position="Стажёр", is_active=False)
    GalleryImage.objects.create(image="gallery/hall.jpg", caption="Главный зал")

    response = client.get(reverse("core:about"))
    content = response.content.decode()

    assert response.status_code == 200
    assert "История нашего ресторана" in content
    assert "Наша миссия" in content
    assert "Наши ценности" in content
    assert "Иван Петров" in content
    assert "Шеф-повар" in content
    assert "Скрытый сотрудник" not in content
    assert "Главный зал" in content


@pytest.mark.django_db
def test_contacts_page_renders(client):
    response = client.get(reverse("core:contacts"))

    assert response.status_code == 200
    content = response.content.decode()
    assert "Форма обратной связи" in content
    assert 'name="email"' in content


@pytest.mark.django_db
def test_contact_form_creates_message_and_redirects(client):
    response = client.post(
        reverse("core:contacts"),
        {
            "name": "Анна",
            "email": "anna@example.com",
            "phone": "+79991234567",
            "message": "Хочу забронировать столик у окна.",
        },
    )

    assert response.status_code == 302
    assert response.url == reverse("core:contacts")
    contact_message = ContactMessage.objects.get()
    assert contact_message.name == "Анна"
    assert contact_message.email == "anna@example.com"
    assert contact_message.message == "Хочу забронировать столик у окна."
    assert not contact_message.is_processed


@pytest.mark.django_db
def test_contact_form_rejects_invalid_data(client):
    response = client.post(
        reverse("core:contacts"),
        {"name": "Анна", "email": "not-an-email", "message": ""},
    )

    assert response.status_code == 200
    assert ContactMessage.objects.count() == 0


@pytest.mark.django_db
def test_contact_form_rejects_honeypot(client):
    response = client.post(
        reverse("core:contacts"),
        {
            "name": "Анна",
            "email": "anna@example.com",
            "message": "Привет",
            "website": "spam-site.example",
        },
    )

    assert response.status_code == 200
    assert ContactMessage.objects.count() == 0
    assert "проверка не пройдена" in response.content.decode()


def test_health_endpoint(client):
    response = client.get(reverse("core:health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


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


@pytest.mark.django_db
def test_seed_demo_command_populates_all_sections(settings, tmp_path):
    from django.core.management import call_command

    from booking.models import Table, Zone

    settings.MEDIA_ROOT = tmp_path

    call_command("seed_demo")

    site_settings = SiteSettings.load()
    assert site_settings.restaurant_name == "Тёплый вечер"
    assert site_settings.phone == "+7 (495) 123-45-67"
    assert Service.objects.filter(is_active=True).count() == 5
    assert TeamMember.objects.filter(is_active=True).count() == 3
    assert Zone.objects.count() == 4
    assert Table.objects.count() == 16
    assert Table.objects.filter(zone__name="Банкетный зал", capacity__gte=12).exists()

    gallery = list(GalleryImage.objects.all())
    assert len(gallery) == 4
    for image in gallery:
        assert image.image.name.startswith("gallery/")
        assert (tmp_path / image.image.name).exists()


@pytest.mark.django_db
def test_seed_demo_command_is_idempotent(settings, tmp_path):
    from django.core.management import call_command

    from booking.models import Table, Zone

    settings.MEDIA_ROOT = tmp_path

    call_command("seed_demo")
    service_count = Service.objects.count()
    team_count = TeamMember.objects.count()
    zone_count = Zone.objects.count()
    table_count = Table.objects.count()
    gallery_files = sorted(path.name for path in (tmp_path / "gallery").iterdir())

    call_command("seed_demo")

    assert Service.objects.count() == service_count
    assert TeamMember.objects.count() == team_count
    assert Zone.objects.count() == zone_count
    assert Table.objects.count() == table_count
    assert GalleryImage.objects.count() == 4
    assert sorted(path.name for path in (tmp_path / "gallery").iterdir()) == gallery_files


@pytest.mark.django_db
def test_seeded_public_pages_show_demo_content(client, settings, tmp_path):
    from django.core.management import call_command

    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo")

    home_response = client.get(reverse("core:home"))
    about_response = client.get(reverse("core:about"))

    assert home_response.status_code == 200
    home_content = home_response.content.decode()
    assert "Тёплый вечер" in home_content
    assert "Банкеты и праздники" in home_content
    assert "Винная карта" in home_content
    assert about_response.status_code == 200
    about_content = about_response.content.decode()
    assert "Алексей Смирнов" in about_content
    assert "Дмитрий Орлов" in about_content
    assert "Главный зал" in about_content
    assert "Столики у окна" in about_content
