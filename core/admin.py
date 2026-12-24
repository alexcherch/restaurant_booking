from django.contrib import admin, messages

from .models import ContactMessage, GalleryImage, Service, SiteSettings, TeamMember


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    readonly_fields = ("updated_at",)
    fieldsets = (
        (
            "Ресторан",
            {"fields": ("restaurant_name", "hero_title", "hero_text")},
        ),
        (
            "Контакты",
            {"fields": ("phone", "email", "address", "map_url")},
        ),
        (
            "Страница «О ресторане»",
            {"fields": ("about_history", "mission", "values")},
        ),
        (
            "Настройки бронирования",
            {
                "fields": (
                    "working_hours_start",
                    "working_hours_end",
                    "slot_step_minutes",
                    "booking_duration_minutes",
                    "cancellation_deadline_hours",
                    "max_booking_days",
                    "max_active_reservations",
                    "auto_confirm",
                )
            },
        ),
        ("Служебное", {"fields": ("updated_at",)}),
    )

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("title", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("title", "description")


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("name", "position", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "position", "bio")


@admin.register(GalleryImage)
class GalleryImageAdmin(admin.ModelAdmin):
    list_display = ("caption", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("caption",)


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "created_at", "is_processed")
    list_filter = ("is_processed", "created_at")
    search_fields = ("name", "email", "phone", "message")
    readonly_fields = ("name", "email", "phone", "message", "created_at", "processed_at")
    fieldsets = (
        ("Отправитель", {"fields": ("name", "email", "phone", "created_at")}),
        ("Сообщение", {"fields": ("message",)}),
        ("Обработка", {"fields": ("is_processed", "processed_at")}),
    )
    actions = ["mark_as_processed"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Отметить как обработанные")
    def mark_as_processed(self, request, queryset):
        updated = 0
        for contact_message in queryset.filter(is_processed=False):
            contact_message.mark_processed()
            updated += 1
        self.message_user(
            request,
            f"Отмечено сообщений: {updated}.",
            level=messages.SUCCESS,
        )
