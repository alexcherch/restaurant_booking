from datetime import datetime, time, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.models import SiteSettings

from .forms import AvailableTablesForm, ReservationForm
from .models import Reservation, Table, Zone
from .services import (
    BookingError,
    build_reservation_interval,
    cancel_reservation,
    create_reservation,
    get_available_tables,
    get_time_slots,
    update_reservation,
    validate_reservation_interval,
)

User = get_user_model()

pytestmark = pytest.mark.django_db


def local_dt(days=1, hour=12, minute=0):
    """Build a timezone-aware datetime in the project timezone."""
    day = timezone.localdate() + timedelta(days=days)
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


@pytest.fixture
def zone():
    return Zone.objects.create(name="Основной зал")


@pytest.fixture
def table(zone):
    return Table.objects.create(zone=zone, number=1, capacity=4)


@pytest.fixture
def user():
    return User.objects.create_user(email="guest@example.com", password="StrongPass123")


@pytest.fixture
def interval():
    start = local_dt(hour=12)
    return start, start + timedelta(hours=2)


@pytest.fixture
def reservation(user, table, interval):
    start, end = interval
    return Reservation.objects.create(
        user=user,
        table=table,
        start_at=start,
        end_at=end,
        guests=2,
    )


class TestTableModels:
    def test_str_methods(self, zone, table):
        assert str(zone) == "Основной зал"
        assert str(table) == "Стол №1 — Основной зал"

    def test_table_number_is_unique_within_zone(self, zone):
        Table.objects.create(zone=zone, number=1, capacity=4)

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Table.objects.create(zone=zone, number=1, capacity=2)

    def test_same_number_in_different_zones_is_allowed(self, zone):
        other_zone = Zone.objects.create(name="Веранда")
        Table.objects.create(zone=zone, number=1, capacity=4)
        Table.objects.create(zone=other_zone, number=1, capacity=4)

        assert Table.objects.filter(number=1).count() == 2


class TestReservationModel:
    def test_default_status_and_str(self, reservation):
        assert reservation.status == Reservation.Status.PENDING
        assert reservation.is_active
        assert "guest@example.com" in str(reservation)
        assert "Стол №1" in str(reservation)

    def test_clean_rejects_invalid_period(self, user, table, interval):
        start, _end = interval
        invalid = Reservation(
            user=user,
            table=table,
            start_at=start,
            end_at=start,
            guests=2,
        )

        with pytest.raises(ValidationError) as exc_info:
            invalid.full_clean()

        assert "end_at" in exc_info.value.message_dict

    def test_clean_rejects_guests_over_capacity(self, user, table, interval):
        start, end = interval
        invalid = Reservation(
            user=user,
            table=table,
            start_at=start,
            end_at=end,
            guests=5,
        )

        with pytest.raises(ValidationError) as exc_info:
            invalid.full_clean()

        assert "guests" in exc_info.value.message_dict

    def test_database_constraint_rejects_invalid_period(self, reservation):
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Reservation.objects.filter(pk=reservation.pk).update(
                    end_at=reservation.start_at,
                )

    def test_cancel_sets_timestamp_and_restore_clears_it(self, reservation):
        reservation.status = Reservation.Status.CANCELLED
        reservation.save()
        assert reservation.cancelled_at is not None

        reservation.status = Reservation.Status.CONFIRMED
        reservation.save()
        assert reservation.cancelled_at is None

    def test_reservations_are_ordered_newest_first(self, user, table, interval):
        start, end = interval
        older = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start,
            end_at=end,
            guests=2,
        )
        newer = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start + timedelta(days=1),
            end_at=end + timedelta(days=1),
            guests=2,
        )

        assert list(Reservation.objects.values_list("pk", flat=True)) == [newer.pk, older.pk]


class TestBookingAdmin:
    @pytest.fixture
    def superuser(self):
        return User.objects.create_superuser(
            email="admin@example.com",
            password="StrongPass123",
        )

    @pytest.mark.parametrize("model_name", ["zone", "table", "reservation"])
    def test_changelist_pages_open(self, client, superuser, model_name):
        client.force_login(superuser)

        response = client.get(reverse(f"admin:booking_{model_name}_changelist"))

        assert response.status_code == 200

    def test_reservation_add_page_opens(self, client, superuser):
        client.force_login(superuser)

        response = client.get(reverse("admin:booking_reservation_add"))

        assert response.status_code == 200

    def test_confirm_action(self, client, superuser, reservation):
        client.force_login(superuser)

        response = client.post(
            reverse("admin:booking_reservation_changelist"),
            {
                "action": "confirm_reservations",
                "_selected_action": [str(reservation.pk)],
            },
        )

        assert response.status_code == 302
        reservation.refresh_from_db()
        assert reservation.status == Reservation.Status.CONFIRMED

    def test_cancel_action_sets_cancelled_at(self, client, superuser, reservation):
        client.force_login(superuser)

        response = client.post(
            reverse("admin:booking_reservation_changelist"),
            {
                "action": "cancel_reservations",
                "_selected_action": [str(reservation.pk)],
            },
        )

        assert response.status_code == 302
        reservation.refresh_from_db()
        assert reservation.status == Reservation.Status.CANCELLED
        assert reservation.cancelled_at is not None


class TestBookingServices:
    def test_time_slots_follow_working_hours_and_step(self):
        slots = get_time_slots()

        assert slots[0] == time(10, 0)
        assert slots[-1] == time(21, 0)
        assert len(slots) == 23

    def test_build_interval_uses_booking_duration(self):
        date = timezone.localdate() + timedelta(days=1)

        start_at, end_at = build_reservation_interval(date, time(12, 0))

        assert timezone.localtime(start_at).time() == time(12, 0)
        assert end_at - start_at == timedelta(minutes=120)

    def test_validate_rejects_past_time(self):
        start_at = local_dt(days=-1)
        end_at = start_at + timedelta(hours=2)

        with pytest.raises(BookingError, match="прошедшее"):
            validate_reservation_interval(start_at, end_at)

    def test_validate_rejects_outside_working_hours(self):
        start_at = local_dt(hour=9)
        end_at = start_at + timedelta(hours=2)

        with pytest.raises(BookingError, match="работает"):
            validate_reservation_interval(start_at, end_at)

    def test_validate_rejects_too_far_future(self):
        settings = SiteSettings.load()
        start_at = local_dt(days=settings.max_booking_days + 1)
        end_at = start_at + timedelta(hours=2)

        with pytest.raises(BookingError, match="не более чем"):
            validate_reservation_interval(start_at, end_at)

    def test_validate_rejects_misaligned_start_time(self):
        start_at = local_dt(hour=12, minute=15)
        end_at = start_at + timedelta(hours=2)

        with pytest.raises(BookingError, match="кратно"):
            validate_reservation_interval(start_at, end_at)

    def test_exclusion_constraint_blocks_overlapping_reservations(self, reservation, user):
        overlapping_start = reservation.start_at + timedelta(minutes=30)
        overlapping_end = reservation.end_at + timedelta(minutes=30)

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Reservation.objects.create(
                    user=user,
                    table=reservation.table,
                    start_at=overlapping_start,
                    end_at=overlapping_end,
                    guests=2,
                )

    def test_get_available_tables_excludes_busy_and_too_small_tables(self, user, zone, table):
        second_table = Table.objects.create(zone=zone, number=2, capacity=4)
        small_table = Table.objects.create(zone=zone, number=3, capacity=2)
        start_at = local_dt(hour=12)
        end_at = start_at + timedelta(hours=2)
        Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )

        available = list(get_available_tables(start_at=start_at, end_at=end_at, guests=4))

        assert second_table in available
        assert table not in available
        assert small_table not in available

    def test_get_available_tables_allows_adjacent_interval(self, user, table):
        start_at = local_dt(hour=12)
        end_at = start_at + timedelta(hours=2)
        Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )

        available = list(
            get_available_tables(
                start_at=end_at,
                end_at=end_at + timedelta(hours=2),
                guests=2,
            )
        )

        assert table in available

    def test_get_available_tables_filters_by_zone(self, zone, table):
        other_zone = Zone.objects.create(name="Веранда")
        veranda_table = Table.objects.create(zone=other_zone, number=10, capacity=4)
        start_at = local_dt(hour=12)
        end_at = start_at + timedelta(hours=2)

        available = list(
            get_available_tables(
                start_at=start_at,
                end_at=end_at,
                guests=2,
                zone=other_zone,
            )
        )

        assert available == [veranda_table]

    def test_create_reservation_success(self, user, table):
        start_at = local_dt(hour=12)
        end_at = start_at + timedelta(hours=2)

        reservation = create_reservation(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=3,
            comment="У окна",
        )

        assert reservation.status == Reservation.Status.PENDING
        assert reservation.end_at == end_at
        assert reservation.comment == "У окна"

    def test_create_reservation_auto_confirms(self, user, table):
        settings = SiteSettings.load()
        settings.auto_confirm = True
        settings.save()
        start_at = local_dt(hour=12)

        reservation = create_reservation(
            user=user,
            table=table,
            start_at=start_at,
            end_at=start_at + timedelta(hours=2),
            guests=2,
        )

        assert reservation.status == Reservation.Status.CONFIRMED

    def test_create_reservation_rejects_overlap(self, user, table):
        start_at = local_dt(hour=12)
        end_at = start_at + timedelta(hours=2)
        create_reservation(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )

        with pytest.raises(BookingError, match="уже забронирован"):
            create_reservation(
                user=user,
                table=table,
                start_at=start_at + timedelta(minutes=30),
                end_at=end_at + timedelta(minutes=30),
                guests=2,
            )

        assert Reservation.objects.count() == 1

    def test_create_reservation_rejects_guests_over_capacity(self, user, table):
        start_at = local_dt(hour=12)

        with pytest.raises(BookingError, match="Вместимость"):
            create_reservation(
                user=user,
                table=table,
                start_at=start_at,
                end_at=start_at + timedelta(hours=2),
                guests=5,
            )

    def test_create_reservation_rejects_inactive_table(self, user, table):
        table.is_active = False
        table.save(update_fields=["is_active"])
        start_at = local_dt(hour=12)

        with pytest.raises(BookingError, match="недоступен"):
            create_reservation(
                user=user,
                table=table,
                start_at=start_at,
                end_at=start_at + timedelta(hours=2),
                guests=2,
            )

    def test_create_reservation_enforces_active_limit(self, user, zone, table):
        settings = SiteSettings.load()
        settings.max_active_reservations = 1
        settings.save()
        second_table = Table.objects.create(zone=zone, number=2, capacity=4)
        start_at = local_dt(hour=12)
        create_reservation(
            user=user,
            table=table,
            start_at=start_at,
            end_at=start_at + timedelta(hours=2),
            guests=2,
        )

        with pytest.raises(BookingError, match="активн"):
            create_reservation(
                user=user,
                table=second_table,
                start_at=start_at + timedelta(hours=4),
                end_at=start_at + timedelta(hours=6),
                guests=2,
            )

    def test_cancelled_reservation_does_not_block_slot(self, user, table, interval):
        start_at, end_at = interval
        reservation = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
            status=Reservation.Status.CANCELLED,
        )

        assert reservation.cancelled_at is not None
        new_reservation = create_reservation(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )

        assert new_reservation.status == Reservation.Status.PENDING

    def test_update_reservation_success(self, user, zone, table, interval):
        start_at, end_at = interval
        reservation = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )
        other_table = Table.objects.create(zone=zone, number=2, capacity=6)
        new_start = start_at + timedelta(hours=4)
        new_end = new_start + timedelta(hours=2)

        updated = update_reservation(
            reservation,
            table=other_table,
            start_at=new_start,
            end_at=new_end,
            guests=4,
            comment="Изменено",
        )

        assert updated.table == other_table
        assert updated.start_at == new_start
        assert updated.guests == 4
        assert updated.comment == "Изменено"

    def test_update_reservation_rejects_overlap(self, user, zone, table, interval):
        start_at, end_at = interval
        reservation = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )
        other_table = Table.objects.create(zone=zone, number=2, capacity=4)
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPass123",
        )
        Reservation.objects.create(
            user=other_user,
            table=other_table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )

        with pytest.raises(BookingError, match="уже забронирован"):
            update_reservation(
                reservation,
                table=other_table,
                start_at=start_at,
                end_at=end_at,
                guests=2,
            )

    def test_update_reservation_respects_deadline(self, user, table):
        start_at = timezone.now() + timedelta(hours=1)
        reservation = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=start_at + timedelta(hours=2),
            guests=2,
        )
        new_start = local_dt(hour=12)

        with pytest.raises(BookingError, match="Изменение брони недоступно"):
            update_reservation(
                reservation,
                table=table,
                start_at=new_start,
                end_at=new_start + timedelta(hours=2),
                guests=2,
            )

    def test_cancel_reservation_success(self, user, table, interval):
        start_at, end_at = interval
        reservation = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )

        cancelled = cancel_reservation(reservation)

        assert cancelled.status == Reservation.Status.CANCELLED
        assert cancelled.cancelled_at is not None

        with pytest.raises(BookingError, match="активную бронь"):
            cancel_reservation(cancelled)

    def test_cancel_reservation_respects_deadline(self, user, table):
        start_at = timezone.now() + timedelta(hours=1)
        reservation = Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=start_at + timedelta(hours=2),
            guests=2,
        )

        with pytest.raises(BookingError, match="Отменить бронь можно"):
            cancel_reservation(reservation)


class TestBookingForms:
    def test_available_tables_form_computes_interval(self):
        date = timezone.localdate() + timedelta(days=1)
        form = AvailableTablesForm(
            {
                "date": date.isoformat(),
                "start_time": "12:00",
                "guests": 2,
                "zone": "",
            }
        )

        assert form.is_valid(), form.errors
        assert timezone.localtime(form.cleaned_data["start_at"]).time() == time(12, 0)
        assert form.cleaned_data["end_at"] - form.cleaned_data["start_at"] == timedelta(minutes=120)

    def test_available_tables_form_rejects_too_far_date(self):
        settings = SiteSettings.load()
        date = timezone.localdate() + timedelta(days=settings.max_booking_days + 1)
        form = AvailableTablesForm(
            {
                "date": date.isoformat(),
                "start_time": "12:00",
                "guests": 2,
                "zone": "",
            }
        )

        assert not form.is_valid()
        assert "start_time" in form.errors

    def test_reservation_form_valid(self, user, table):
        date = timezone.localdate() + timedelta(days=1)
        form = ReservationForm(
            {
                "date": date.isoformat(),
                "start_time": "12:00",
                "guests": 2,
                "table": table.pk,
                "comment": "У окна",
            }
        )

        assert form.is_valid(), form.errors
        assert form.cleaned_data["start_at"] == local_dt(hour=12)
        assert form.instance.start_at == local_dt(hour=12)
        assert form.instance.end_at == local_dt(hour=14)

    def test_reservation_form_rejects_guests_over_capacity(self, user, table):
        date = timezone.localdate() + timedelta(days=1)
        form = ReservationForm(
            {
                "date": date.isoformat(),
                "start_time": "12:00",
                "guests": 5,
                "table": table.pk,
                "comment": "",
            }
        )

        assert not form.is_valid()
        assert "guests" in form.errors

    def test_reservation_form_populates_initial_from_instance(self, reservation):
        form = ReservationForm(instance=reservation)

        assert form.fields["date"].initial == timezone.localtime(reservation.start_at).date()
        assert form.fields["start_time"].initial == "12:00"

    def test_reservation_form_excludes_inactive_tables(self, zone, table):
        inactive_table = Table.objects.create(
            zone=zone,
            number=2,
            capacity=4,
            is_active=False,
        )
        form = ReservationForm()

        assert table in form.fields["table"].queryset
        assert inactive_table not in form.fields["table"].queryset


class TestBookingViews:
    def test_booking_create_requires_login(self, client):
        response = client.get(reverse("booking:create"))

        assert response.status_code == 302
        assert reverse("accounts:login") in response.url

    def test_booking_create_page_renders(self, client, user):
        client.force_login(user)

        response = client.get(reverse("booking:create"))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Параметры бронирования" in content
        assert 'name="start_time"' in content

    def test_booking_create_redirects_to_available_tables(self, client, user):
        client.force_login(user)
        date = (timezone.localdate() + timedelta(days=1)).isoformat()

        response = client.post(
            reverse("booking:create"),
            {"date": date, "start_time": "12:00", "guests": 2, "zone": ""},
        )

        assert response.status_code == 302
        parsed = urlparse(response.url)
        assert parsed.path == reverse("booking:available")
        query = parse_qs(parsed.query)
        assert query["date"] == [date]
        assert query["start_time"] == ["12:00"]
        assert query["guests"] == ["2"]

    def test_available_tables_page_shows_free_tables_and_form(self, client, user, table):
        client.force_login(user)
        date = (timezone.localdate() + timedelta(days=1)).isoformat()

        response = client.get(
            reverse("booking:available"),
            {"date": date, "start_time": "12:00", "guests": 2, "zone": ""},
        )

        assert response.status_code == 200
        content = response.content.decode()
        assert "Стол №1" in content
        assert "Подтверждение брони" in content
        assert "Забронировать столик" in content

    def test_available_tables_page_redirects_on_invalid_query(self, client, user):
        client.force_login(user)

        response = client.get(reverse("booking:available"), {"date": "bad"})

        assert response.status_code == 302
        assert response.url == reverse("booking:create")

    def test_available_tables_page_shows_notice_when_nothing_free(
        self, client, user, table, interval
    ):
        start_at, end_at = interval
        Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )
        client.force_login(user)
        date = timezone.localtime(start_at).date().isoformat()

        response = client.get(
            reverse("booking:available"),
            {"date": date, "start_time": "12:00", "guests": 2, "zone": ""},
        )

        assert response.status_code == 200
        assert "свободных столиков нет" in response.content.decode()

    def test_create_reservation_from_available_page(self, client, user, table):
        client.force_login(user)
        date = (timezone.localdate() + timedelta(days=1)).isoformat()

        response = client.post(
            reverse("booking:available"),
            {
                "date": date,
                "start_time": "12:00",
                "guests": 2,
                "zone": "",
                "table": table.pk,
                "comment": "У окна",
            },
        )

        reservation = Reservation.objects.get()
        assert response.status_code == 302
        assert response.url == reverse("booking:detail", args=[reservation.pk])
        assert reservation.user == user
        assert reservation.table == table
        assert reservation.comment == "У окна"
        assert reservation.status == Reservation.Status.PENDING

    def test_create_reservation_rejects_busy_table(self, client, user, table, interval):
        start_at, end_at = interval
        Reservation.objects.create(
            user=user,
            table=table,
            start_at=start_at,
            end_at=end_at,
            guests=2,
        )
        client.force_login(user)
        date = timezone.localtime(start_at).date().isoformat()

        response = client.post(
            reverse("booking:available"),
            {
                "date": date,
                "start_time": "12:00",
                "guests": 2,
                "zone": "",
                "table": table.pk,
                "comment": "",
            },
        )

        assert response.status_code == 200
        assert Reservation.objects.count() == 1

    def test_reservation_detail_requires_login(self, client, reservation):
        response = client.get(reverse("booking:detail", args=[reservation.pk]))

        assert response.status_code == 302
        assert reverse("accounts:login") in response.url

    def test_reservation_detail_shows_own_reservation(self, client, user, reservation):
        client.force_login(user)

        response = client.get(reverse("booking:detail", args=[reservation.pk]))

        assert response.status_code == 200
        content = response.content.decode()
        assert f"Бронь №{reservation.pk}" in content
        assert "Ожидает подтверждения" in content
        assert "Изменить бронь" in content
        assert "Отменить бронь" in content

    def test_reservation_detail_hides_actions_for_cancelled(self, client, user, reservation):
        reservation.status = Reservation.Status.CANCELLED
        reservation.save()
        client.force_login(user)

        response = client.get(reverse("booking:detail", args=[reservation.pk]))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Отменено" in content
        assert "Отменить бронь" not in content

    def test_reservation_detail_is_forbidden_for_other_user(self, client, reservation):
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPass123",
        )
        client.force_login(other_user)

        response = client.get(reverse("booking:detail", args=[reservation.pk]))

        assert response.status_code == 404

    def test_edit_reservation_get(self, client, user, reservation):
        client.force_login(user)

        response = client.get(reverse("booking:edit", args=[reservation.pk]))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Изменение брони" in content
        assert "Сохранить изменения" in content

    def test_edit_reservation_updates_fields(self, client, user, zone, table, reservation):
        second_table = Table.objects.create(zone=zone, number=2, capacity=6)
        client.force_login(user)
        date = timezone.localtime(reservation.start_at).date().isoformat()

        response = client.post(
            reverse("booking:edit", args=[reservation.pk]),
            {
                "date": date,
                "start_time": "14:00",
                "guests": 4,
                "table": second_table.pk,
                "comment": "Перенесли на вечер",
            },
        )

        assert response.status_code == 302
        assert response.url == reverse("booking:detail", args=[reservation.pk])
        reservation.refresh_from_db()
        assert reservation.table == second_table
        assert timezone.localtime(reservation.start_at).time() == time(14, 0)
        assert reservation.end_at - reservation.start_at == timedelta(hours=2)
        assert reservation.guests == 4
        assert reservation.comment == "Перенесли на вечер"

    def test_edit_reservation_rejects_overlap(self, client, user, zone, table, reservation):
        second_table = Table.objects.create(zone=zone, number=2, capacity=4)
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPass123",
        )
        Reservation.objects.create(
            user=other_user,
            table=second_table,
            start_at=reservation.start_at,
            end_at=reservation.end_at,
            guests=2,
        )
        client.force_login(user)
        date = timezone.localtime(reservation.start_at).date().isoformat()

        response = client.post(
            reverse("booking:edit", args=[reservation.pk]),
            {
                "date": date,
                "start_time": "12:00",
                "guests": 2,
                "table": second_table.pk,
                "comment": "",
            },
        )

        assert response.status_code == 200
        assert "уже забронирован" in response.content.decode()
        reservation.refresh_from_db()
        assert reservation.table == table

    def test_edit_reservation_is_forbidden_for_other_user(self, client, reservation):
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPass123",
        )
        client.force_login(other_user)

        response = client.get(reverse("booking:edit", args=[reservation.pk]))

        assert response.status_code == 404

    def test_edit_reservation_rejects_inactive(self, client, user, reservation):
        reservation.status = Reservation.Status.CANCELLED
        reservation.save()
        client.force_login(user)

        response = client.get(reverse("booking:edit", args=[reservation.pk]))

        assert response.status_code == 302
        assert response.url == reverse("booking:detail", args=[reservation.pk])

    def test_cancel_reservation_post(self, client, user, reservation):
        client.force_login(user)

        response = client.post(reverse("booking:cancel", args=[reservation.pk]))

        assert response.status_code == 302
        assert response.url == reverse("booking:detail", args=[reservation.pk])
        reservation.refresh_from_db()
        assert reservation.status == Reservation.Status.CANCELLED
        assert reservation.cancelled_at is not None

    def test_cancel_reservation_requires_post(self, client, user, reservation):
        client.force_login(user)

        response = client.get(reverse("booking:cancel", args=[reservation.pk]))

        assert response.status_code == 405

    def test_cancel_reservation_is_forbidden_for_other_user(self, client, reservation):
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPass123",
        )
        client.force_login(other_user)

        response = client.post(reverse("booking:cancel", args=[reservation.pk]))

        assert response.status_code == 404
        reservation.refresh_from_db()
        assert reservation.status == Reservation.Status.PENDING

    def test_profile_shows_reservations_and_actions(self, client, user, reservation):
        client.force_login(user)

        response = client.get(reverse("accounts:profile"))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Мои брони" in content
        assert "Основной зал" in content
        assert "Ожидает подтверждения" in content
        assert reverse("booking:edit", args=[reservation.pk]) in content
        assert reverse("booking:cancel", args=[reservation.pk]) in content

    def test_profile_shows_only_own_reservations(self, client, user, reservation):
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPass123",
        )
        client.force_login(other_user)

        response = client.get(reverse("accounts:profile"))

        assert response.status_code == 200
        content = response.content.decode()
        assert "У вас пока нет броней" in content
        assert reverse("booking:detail", args=[reservation.pk]) not in content
