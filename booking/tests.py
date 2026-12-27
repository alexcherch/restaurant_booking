from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from .models import Reservation, Table, Zone

User = get_user_model()

pytestmark = pytest.mark.django_db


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
    start = timezone.now() + timedelta(days=1)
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
