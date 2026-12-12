from django.urls import path
from monitor import views

app_name = "monitor"

urlpatterns = [
    path("cron/atualizar/", views.cron_atualizar, name="cron_atualizar"),
    path("", views.dashboard, name="dashboard"),
    path("pico/<int:pico_id>/", views.dashboard, name="dashboard_pico"),
    path("api/relatos/", views.api_relatos, name="api_relatos"),
    path("api/relatos/criar/", views.api_criar_relato, name="api_criar_relato"),
    path("api/relatos/<int:relato_id>/curtir/", views.api_curtir_relato, name="api_curtir_relato"),
    path("api/ranking/", views.api_ranking_riders, name="api_ranking_riders"),
]