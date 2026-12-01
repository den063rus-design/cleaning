from django.urls import path

from . import views

urlpatterns = [
    path("", views.schedule, name="home"),
    path("schedule/", views.schedule, name="schedule"),
    path("schedule/add/", views.assignment_form, name="assignment_add"),
    path("schedule/<int:pk>/edit/", views.assignment_form, name="assignment_edit"),
    path("schedule/<int:pk>/delete/", views.assignment_delete, name="assignment_delete"),
    path("stores/", views.store_list, name="store_list"),
    path("stores/add/", views.store_form, name="store_add"),
    path("stores/<int:pk>/edit/", views.store_form, name="store_edit"),
    path("cleaners/", views.cleaner_list, name="cleaner_list"),
    path("cleaners/add/", views.cleaner_form, name="cleaner_add"),
    path("cleaners/<int:pk>/edit/", views.cleaner_form, name="cleaner_edit"),
    path("map/", views.map_view, name="map"),
    path("reports/export/", views.export_report, name="report_export"),
    path("settings/", views.settings_view, name="settings"),
]
