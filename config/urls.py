from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

admin.site.site_header = "Чистый график — управление системой"
admin.site.site_title = "Администрирование CRM уборки"
admin.site.index_title = "Настройка пользователей и справочников"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("crm.urls")),
]
