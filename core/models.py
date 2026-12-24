from datetime import time

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class SiteSettings(models.Model):
    """Singleton with site content, contacts and booking rules."""

    restaurant_name = models.CharField("Название ресторана", max_length=120, default="Ресторан")
    phone = models.CharField("Телефон", max_length=30, default="+7 (495) 000-00-00")
    email = models.EmailField("Email", default="info@restaurant.local")
    address = models.CharField(
        "Адрес",
        max_length=255,
        default="г. Москва, ул. Примерная, д. 1",
    )
    map_url = models.URLField("Ссылка на карту", blank=True)

    working_hours_start = models.TimeField("Открытие", default=time(10, 0))
    working_hours_end = models.TimeField("Закрытие", default=time(23, 0))
    slot_step_minutes = models.PositiveSmallIntegerField("Шаг слотов, мин", default=30)
    booking_duration_minutes = models.PositiveSmallIntegerField(
        "Длительность брони, мин",
        default=120,
    )
    cancellation_deadline_hours = models.PositiveSmallIntegerField(
        "Дедлайн отмены, ч",
        default=2,
    )
    max_booking_days = models.PositiveSmallIntegerField(
        "Горизонт бронирования, дней",
        default=30,
    )
    max_active_reservations = models.PositiveSmallIntegerField(
        "Максимум активных броней",
        default=3,
    )
    auto_confirm = models.BooleanField("Автоподтверждение броней", default=False)

    hero_title = models.CharField(
        "Заголовок на главной",
        max_length=200,
        default="Столик для особенного вечера",
    )
    hero_text = models.TextField(
        "Текст на главной",
        blank=True,
        default=(
            "Уютная атмосфера, авторская кухня и внимание к каждой детали. "
            "Забронируйте столик онлайн и приходите в гости."
        ),
    )
    about_history = models.TextField("История ресторана", blank=True)
    mission = models.TextField("Миссия", blank=True)
    values = models.TextField("Ценности", blank=True)

    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        verbose_name = "Настройки сайта"
        verbose_name_plural = "Настройки сайта"
        constraints = [
            models.CheckConstraint(
                condition=Q(working_hours_end__gt=F("working_hours_start")),
                name="site_working_hours_valid",
            ),
            models.CheckConstraint(
                condition=Q(slot_step_minutes__gt=0),
                name="site_slot_step_positive",
            ),
            models.CheckConstraint(
                condition=Q(booking_duration_minutes__gt=0),
                name="site_booking_duration_positive",
            ),
            models.CheckConstraint(
                condition=Q(max_booking_days__gte=1),
                name="site_max_booking_days_positive",
            ),
            models.CheckConstraint(
                condition=Q(max_active_reservations__gte=1),
                name="site_max_active_reservations_positive",
            ),
        ]

    def __str__(self) -> str:
        return self.restaurant_name

    def save(self, *args, **kwargs):
        self.pk = 1
        if type(self).objects.filter(pk=1).exists():
            kwargs.pop("force_insert", None)
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> SiteSettings:
        """Return the single settings row, creating it with defaults if needed."""
        settings, _created = cls.objects.get_or_create(pk=1)
        return settings

    def clean(self) -> None:
        super().clean()
        if self.working_hours_start and self.working_hours_end:
            if self.working_hours_end <= self.working_hours_start:
                raise ValidationError(
                    {"working_hours_end": "Время закрытия должно быть позже времени открытия."}
                )


class Service(models.Model):
    """Service shown on the home page."""

    title = models.CharField("Название", max_length=120)
    description = models.TextField("Описание")
    icon = models.CharField(
        "Иконка",
        max_length=50,
        blank=True,
        help_text="Например, эмодзи 🍽 или короткий символ.",
    )
    sort_order = models.PositiveSmallIntegerField("Порядок", default=0)
    is_active = models.BooleanField("Активна", default=True)

    class Meta:
        verbose_name = "Услуга"
        verbose_name_plural = "Услуги"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.title


class TeamMember(models.Model):
    """Restaurant team member shown on the about page."""

    name = models.CharField("Имя", max_length=120)
    position = models.CharField("Должность", max_length=120)
    bio = models.TextField("О себе", blank=True)
    photo = models.ImageField("Фото", upload_to="team/", blank=True)
    sort_order = models.PositiveSmallIntegerField("Порядок", default=0)
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Сотрудник"
        verbose_name_plural = "Команда"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return f"{self.name} — {self.position}"


class GalleryImage(models.Model):
    """Photo in the restaurant gallery."""

    image = models.ImageField("Изображение", upload_to="gallery/")
    caption = models.CharField("Подпись", max_length=200, blank=True)
    sort_order = models.PositiveSmallIntegerField("Порядок", default=0)
    is_active = models.BooleanField("Активна", default=True)

    class Meta:
        verbose_name = "Фото галереи"
        verbose_name_plural = "Галерея"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.caption or f"Фото #{self.pk}"


class ContactMessage(models.Model):
    """Message sent from the public contact form."""

    name = models.CharField("Имя", max_length=120)
    email = models.EmailField("Email")
    phone = models.CharField("Телефон", max_length=30, blank=True)
    message = models.TextField("Сообщение")
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    is_processed = models.BooleanField("Обработано", default=False)
    processed_at = models.DateTimeField("Обработано в", null=True, blank=True)

    class Meta:
        verbose_name = "Сообщение обратной связи"
        verbose_name_plural = "Сообщения обратной связи"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} <{self.email}>"

    def mark_processed(self) -> None:
        """Mark the message as processed."""
        self.is_processed = True
        self.processed_at = timezone.now()
        self.save(update_fields=["is_processed", "processed_at"])
