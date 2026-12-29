from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Func, Q, Value
from django.utils import timezone


class Zone(models.Model):
    """Hall or zone of the restaurant."""

    name = models.CharField("Название", max_length=100, unique=True)
    description = models.TextField("Описание", blank=True)
    is_active = models.BooleanField("Активна", default=True)
    sort_order = models.PositiveSmallIntegerField("Порядок", default=0)

    class Meta:
        verbose_name = "Зона"
        verbose_name_plural = "Зоны"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name


class Table(models.Model):
    """Restaurant table that can be reserved."""

    zone = models.ForeignKey(
        Zone,
        verbose_name="Зона",
        on_delete=models.PROTECT,
        related_name="tables",
    )
    number = models.PositiveSmallIntegerField(
        "Номер стола",
        validators=[MinValueValidator(1)],
    )
    capacity = models.PositiveSmallIntegerField(
        "Вместимость",
        validators=[MinValueValidator(1)],
    )
    description = models.TextField("Описание", blank=True)
    image = models.ImageField("Фото", upload_to="tables/", blank=True)
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Столик"
        verbose_name_plural = "Столики"
        ordering = ["zone_id", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["zone", "number"],
                name="table_unique_zone_number",
            ),
            models.CheckConstraint(
                condition=Q(number__gte=1),
                name="table_number_positive",
            ),
            models.CheckConstraint(
                condition=Q(capacity__gte=1),
                name="table_capacity_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"Стол №{self.number} — {self.zone.name}"


class Reservation(models.Model):
    """Table reservation for a time interval."""

    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает подтверждения"
        CONFIRMED = "confirmed", "Подтверждено"
        CANCELLED = "cancelled", "Отменено"
        COMPLETED = "completed", "Завершено"

    ACTIVE_STATUSES = (Status.PENDING, Status.CONFIRMED)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Клиент",
        on_delete=models.CASCADE,
        related_name="reservations",
    )
    table = models.ForeignKey(
        Table,
        verbose_name="Столик",
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    start_at = models.DateTimeField("Начало")
    end_at = models.DateTimeField("Окончание")
    guests = models.PositiveSmallIntegerField(
        "Гостей",
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    comment = models.TextField("Комментарий", blank=True)
    cancelled_at = models.DateTimeField("Отменено в", null=True, blank=True)
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        verbose_name = "Бронь"
        verbose_name_plural = "Брони"
        ordering = ["-start_at"]
        indexes = [
            models.Index(fields=["table", "start_at"], name="reservation_table_start_idx"),
            models.Index(fields=["user", "start_at"], name="reservation_user_start_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_at__gt=F("start_at")),
                name="reservation_period_valid",
            ),
            models.CheckConstraint(
                condition=Q(guests__gte=1),
                name="reservation_guests_positive",
            ),
            ExclusionConstraint(
                name="reservation_no_table_overlap",
                expressions=[
                    ("table", RangeOperators.EQUAL),
                    (
                        Func(
                            F("start_at"),
                            F("end_at"),
                            Value("[)"),
                            function="TSTZRANGE",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(status__in=["pending", "confirmed"]),
            ),
        ]

    def __str__(self) -> str:
        return f"Бронь #{self.pk} — {self.user.email}, {self.table}, {self.start_at:%d.%m.%Y %H:%M}"

    @property
    def is_active(self) -> bool:
        """Whether the reservation still occupies the table."""
        return self.status in self.ACTIVE_STATUSES

    @property
    def status_badge_class(self) -> str:
        """Bootstrap badge class matching the reservation status."""
        return {
            self.Status.PENDING: "text-bg-warning",
            self.Status.CONFIRMED: "text-bg-success",
            self.Status.CANCELLED: "text-bg-secondary",
            self.Status.COMPLETED: "text-bg-dark",
        }.get(self.status, "text-bg-secondary")

    def clean(self) -> None:
        super().clean()
        errors = {}
        if self.start_at and self.end_at and self.end_at <= self.start_at:
            errors["end_at"] = "Время окончания должно быть позже времени начала."
        if self.guests and self.table_id and self.guests > self.table.capacity:
            errors["guests"] = (
                f"Количество гостей не может превышать вместимость столика ({self.table.capacity})."
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.status == self.Status.CANCELLED:
            if self.cancelled_at is None:
                self.cancelled_at = timezone.now()
        else:
            self.cancelled_at = None
        super().save(*args, **kwargs)
