from django.contrib import admin, messages
from django.utils import timezone

from .models import Reservation, Table, Zone


@admin.register(Zone)
class ZoneAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "description")


@admin.register(Table)
class TableAdmin(admin.ModelAdmin):
    list_display = ("number", "zone", "capacity", "is_active")
    list_editable = ("capacity", "is_active")
    list_filter = ("zone", "is_active")
    search_fields = ("description", "zone__name")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "table",
        "start_at",
        "end_at",
        "guests",
        "status",
        "created_at",
    )
    list_filter = ("status", "table__zone", "start_at")
    search_fields = ("user__email", "user__phone", "table__zone__name", "comment")
    autocomplete_fields = ("user", "table")
    list_select_related = ("user", "table", "table__zone")
    date_hierarchy = "start_at"
    radio_fields = {"status": admin.HORIZONTAL}
    readonly_fields = ("created_at", "updated_at", "cancelled_at")
    actions = ["confirm_reservations", "complete_reservations", "cancel_reservations"]

    @admin.action(description="Подтвердить выбранные брони")
    def confirm_reservations(self, request, queryset):
        updated = queryset.filter(status=Reservation.Status.PENDING).update(
            status=Reservation.Status.CONFIRMED,
            cancelled_at=None,
        )
        self.message_user(
            request,
            f"Подтверждено броней: {updated}.",
            level=messages.SUCCESS,
        )

    @admin.action(description="Завершить выбранные брони")
    def complete_reservations(self, request, queryset):
        updated = queryset.filter(status=Reservation.Status.CONFIRMED).update(
            status=Reservation.Status.COMPLETED,
            cancelled_at=None,
        )
        self.message_user(
            request,
            f"Завершено броней: {updated}.",
            level=messages.SUCCESS,
        )

    @admin.action(description="Отменить выбранные брони")
    def cancel_reservations(self, request, queryset):
        updated = queryset.filter(
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED]
        ).update(
            status=Reservation.Status.CANCELLED,
            cancelled_at=timezone.now(),
        )
        self.message_user(
            request,
            f"Отменено броней: {updated}.",
            level=messages.SUCCESS,
        )
