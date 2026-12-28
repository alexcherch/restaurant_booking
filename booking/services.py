from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from core.models import SiteSettings

from .models import Reservation, Table


class BookingError(Exception):
    """Business rule violation during booking operations."""


def build_reservation_interval(
    date,
    start_time: time,
    settings: SiteSettings | None = None,
) -> tuple[datetime, datetime]:
    """Build timezone-aware start/end datetimes from date and start time."""
    settings = settings or SiteSettings.load()
    start_at = timezone.make_aware(datetime.combine(date, start_time))
    end_at = start_at + timedelta(minutes=settings.booking_duration_minutes)
    return start_at, end_at


def get_time_slots(settings: SiteSettings | None = None) -> list[time]:
    """Return possible reservation start times for the working hours."""
    settings = settings or SiteSettings.load()
    start_minutes = settings.working_hours_start.hour * 60 + settings.working_hours_start.minute
    end_minutes = settings.working_hours_end.hour * 60 + settings.working_hours_end.minute
    last_start = end_minutes - settings.booking_duration_minutes
    step = settings.slot_step_minutes

    slots = []
    current = start_minutes
    while current <= last_start:
        slots.append(time(current // 60, current % 60))
        current += step
    return slots


def validate_reservation_interval(
    start_at: datetime,
    end_at: datetime,
    settings: SiteSettings | None = None,
    now: datetime | None = None,
) -> None:
    """Validate the reservation interval against site booking rules."""
    settings = settings or SiteSettings.load()
    now = now or timezone.now()

    if timezone.is_naive(start_at):
        start_at = timezone.make_aware(start_at)
    if timezone.is_naive(end_at):
        end_at = timezone.make_aware(end_at)

    if end_at <= start_at:
        raise BookingError("Время окончания должно быть позже времени начала.")

    start_local = timezone.localtime(start_at)
    end_local = timezone.localtime(end_at)
    today = timezone.localdate(now)

    if start_at <= now:
        raise BookingError("Нельзя забронировать столик на прошедшее время.")

    if start_local.date() > today + timedelta(days=settings.max_booking_days):
        raise BookingError(
            f"Бронирование доступно не более чем на {settings.max_booking_days} дней вперёд."
        )

    if end_local.date() != start_local.date():
        raise BookingError("Бронирование должно заканчиваться в день начала.")

    if (
        start_local.time() < settings.working_hours_start
        or end_local.time() > settings.working_hours_end
    ):
        open_time = settings.working_hours_start.strftime("%H:%M")
        close_time = settings.working_hours_end.strftime("%H:%M")
        raise BookingError(
            f"Ресторан работает с {open_time} до {close_time}. "
            "Выберите время в пределах часов работы."
        )

    start_minutes = start_local.hour * 60 + start_local.minute
    if start_local.second or start_local.microsecond or start_minutes % settings.slot_step_minutes:
        raise BookingError(f"Время начала должно быть кратно {settings.slot_step_minutes} минутам.")


def get_available_tables(
    *,
    start_at: datetime,
    end_at: datetime,
    guests: int,
    zone=None,
    exclude_reservation: Reservation | None = None,
):
    """Return active tables that fit guests and have no overlapping reservation."""
    if guests < 1:
        raise BookingError("Количество гостей должно быть не меньше 1.")

    overlapping = Reservation.objects.filter(
        table=OuterRef("pk"),
        status__in=Reservation.ACTIVE_STATUSES,
        start_at__lt=end_at,
        end_at__gt=start_at,
    )
    if exclude_reservation is not None and exclude_reservation.pk:
        overlapping = overlapping.exclude(pk=exclude_reservation.pk)

    queryset = (
        Table.objects.filter(
            is_active=True,
            zone__is_active=True,
            capacity__gte=guests,
        )
        .filter(~Exists(overlapping))
        .select_related("zone")
        .order_by("zone__sort_order", "zone__name", "number")
    )
    if zone is not None:
        queryset = queryset.filter(zone=zone)
    return queryset


def _check_active_limit(
    user,
    settings: SiteSettings,
    now: datetime,
    exclude_pk: int | None = None,
) -> None:
    active = Reservation.objects.filter(
        user=user,
        status__in=Reservation.ACTIVE_STATUSES,
        start_at__gt=now,
    )
    if exclude_pk:
        active = active.exclude(pk=exclude_pk)
    if active.count() >= settings.max_active_reservations:
        raise BookingError(
            f"У вас уже {settings.max_active_reservations} активные брони. "
            "Отмените одну из них или выберите другую дату."
        )


def _check_table_and_guests(table: Table, guests: int) -> None:
    if not table.is_active or not table.zone.is_active:
        raise BookingError("Выбранный столик недоступен для бронирования.")
    if guests < 1:
        raise BookingError("Количество гостей должно быть не меньше 1.")
    if guests > table.capacity:
        raise BookingError(f"Вместимость столика — {table.capacity} чел.")


def _has_overlap(table: Table, start_at: datetime, end_at: datetime, exclude_pk=None) -> bool:
    overlapping = Reservation.objects.filter(
        table=table,
        status__in=Reservation.ACTIVE_STATUSES,
        start_at__lt=end_at,
        end_at__gt=start_at,
    )
    if exclude_pk:
        overlapping = overlapping.exclude(pk=exclude_pk)
    return overlapping.exists()


@transaction.atomic
def create_reservation(
    *,
    user,
    table: Table,
    start_at: datetime,
    end_at: datetime,
    guests: int,
    comment: str = "",
    settings: SiteSettings | None = None,
) -> Reservation:
    """Create a reservation safely: locks the table and rechecks conflicts."""
    settings = settings or SiteSettings.load()
    now = timezone.now()
    validate_reservation_interval(start_at, end_at, settings, now=now)

    # Lock the user row to serialize the active reservations limit check.
    user.__class__.objects.select_for_update().get(pk=user.pk)
    locked_table = Table.objects.select_for_update().select_related("zone").get(pk=table.pk)
    _check_table_and_guests(locked_table, guests)
    _check_active_limit(user, settings, now)

    if _has_overlap(locked_table, start_at, end_at):
        raise BookingError("Этот столик уже забронирован на выбранное время.")

    status = Reservation.Status.CONFIRMED if settings.auto_confirm else Reservation.Status.PENDING
    try:
        with transaction.atomic():
            return Reservation.objects.create(
                user=user,
                table=locked_table,
                start_at=start_at,
                end_at=end_at,
                guests=guests,
                comment=comment,
                status=status,
            )
    except IntegrityError as exc:
        raise BookingError("Этот столик уже забронирован на выбранное время.") from exc


@transaction.atomic
def update_reservation(
    reservation: Reservation,
    *,
    table: Table,
    start_at: datetime,
    end_at: datetime,
    guests: int,
    comment: str = "",
    settings: SiteSettings | None = None,
) -> Reservation:
    """Change an active reservation before the cancellation deadline."""
    settings = settings or SiteSettings.load()
    now = timezone.now()
    reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)

    if reservation.status not in Reservation.ACTIVE_STATUSES:
        raise BookingError("Изменять можно только активные брони.")
    if reservation.start_at - now < timedelta(hours=settings.cancellation_deadline_hours):
        raise BookingError(
            f"Изменение брони недоступно менее чем за "
            f"{settings.cancellation_deadline_hours} ч до начала."
        )

    validate_reservation_interval(start_at, end_at, settings, now=now)
    locked_table = Table.objects.select_for_update().select_related("zone").get(pk=table.pk)
    _check_table_and_guests(locked_table, guests)

    if _has_overlap(locked_table, start_at, end_at, exclude_pk=reservation.pk):
        raise BookingError("Этот столик уже забронирован на выбранное время.")

    reservation.table = locked_table
    reservation.start_at = start_at
    reservation.end_at = end_at
    reservation.guests = guests
    reservation.comment = comment

    try:
        with transaction.atomic():
            reservation.save()
    except IntegrityError as exc:
        raise BookingError("Этот столик уже забронирован на выбранное время.") from exc

    return reservation


@transaction.atomic
def cancel_reservation(
    reservation: Reservation,
    *,
    settings: SiteSettings | None = None,
) -> Reservation:
    """Cancel an active reservation before the cancellation deadline."""
    settings = settings or SiteSettings.load()
    reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)

    if reservation.status not in Reservation.ACTIVE_STATUSES:
        raise BookingError("Отменить можно только активную бронь.")
    if reservation.start_at - timezone.now() < timedelta(
        hours=settings.cancellation_deadline_hours
    ):
        raise BookingError(
            f"Отменить бронь можно не позднее чем за "
            f"{settings.cancellation_deadline_hours} ч до начала."
        )

    reservation.status = Reservation.Status.CANCELLED
    reservation.save(update_fields=["status", "cancelled_at", "updated_at"])
    return reservation
