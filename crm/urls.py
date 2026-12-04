from django.urls import path

from . import registry_views, views

urlpatterns = [
    path("registry/geocode/", registry_views.geocode_address, name="registry_geocode"),
    path("registry/map-data/", registry_views.map_data, name="registry_map_data"),
    path("registry/", registry_views.registry, name="registry"),
    path("registry/import/", registry_views.import_upload, name="registry_import"),
    path("registry/import/<uuid:pk>/", registry_views.import_preview, name="registry_import_preview"),
    path("registry/export/<int:city_id>/", registry_views.export_registry, name="registry_export"),
    path("registry/update/<str:kind>/<int:pk>/", registry_views.update_cell, name="registry_update"),
    path("registry/stores/<int:pk>/people/", registry_views.add_link, name="registry_add_link"),
    path("registry/links/<int:pk>/detach/", registry_views.detach_link, name="registry_detach"),
    path("", views.home, name="home"),
    path("schedule/", views.schedule, name="schedule"),
    path("schedule/stores/<int:store_id>/cleaners/", views.schedule_cleaners, name="schedule_cleaners"),
    path("schedule/add/", views.assignment_form, name="assignment_add"),
    path("schedule/<int:pk>/edit/", views.assignment_form, name="assignment_edit"),
    path("schedule/<int:pk>/delete/", views.assignment_delete, name="assignment_delete"),
    path("stores/", views.store_list, name="store_list"),
    path("stores/add/", views.store_form, name="store_add"),
    path("stores/<int:pk>/staff/", views.store_staff_detail, name="store_staff_detail"),
    path("stores/<int:pk>/edit/", views.store_form, name="store_edit"),
    path("cleaners/", views.cleaner_list, name="cleaner_list"),
    path("cleaners/add/", views.cleaner_form, name="cleaner_add"),
    path("cleaners/<int:pk>/edit/", views.cleaner_form, name="cleaner_edit"),
    path("reports/export/", views.export_report, name="report_export"),
    path("settings/", views.settings_view, name="settings"),
]
