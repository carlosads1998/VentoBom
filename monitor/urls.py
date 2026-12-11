from django.urls import path
from monitor import views

app_name = "monitor"

urlpatterns = [
    path("cron/atualizar/", views.cron_atualizar, name="cron_atualizar"),
path("", views.dashboard, name="dashboard"),
path("pico/<int:pico_id>/", views.dashboard, name="dashboard_pico"),
]
