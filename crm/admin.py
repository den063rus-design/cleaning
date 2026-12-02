from django.contrib import admin

from .models import AppSetting, City, Cleaner, CleanerStore, ScheduleEntry, Store


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("name", "source_number", "address", "city", "status", "latitude", "longitude")
    list_filter = ("city", "status")
    search_fields = ("name", "address")


@admin.register(Cleaner)
class CleanerAdmin(admin.ModelAdmin):
    list_display = ("display_name", "last_name", "first_name", "phone", "status", "is_cleaner")
    list_filter = ("status", "is_cleaner")
    search_fields = ("display_name", "last_name", "first_name", "phone")


@admin.register(CleanerStore)
class CleanerStoreAdmin(admin.ModelAdmin):
    list_display = ("cleaner", "store", "role", "employment", "is_active", "start_date", "end_date")
    list_filter = ("store__city", "role", "is_active")


@admin.register(ScheduleEntry)
class ScheduleEntryAdmin(admin.ModelAdmin):
    list_display = ("date", "store", "cleaner", "status", "start_time", "end_time")
    list_filter = ("store__city", "status", "date")
    search_fields = ("store__name", "store__address", "cleaner__last_name", "comment")


@admin.register(AppSetting)
class AppSettingAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return request.user.is_superuser and not AppSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
