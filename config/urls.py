from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include(("monitor.urls", "monitor"), namespace="monitor")),
    path('accounts/', include('allauth.urls')),
]