from django.urls import path
from monitor import views

app_name = "monitor"

urlpatterns = [
    path("previsao/", views.previsao_view, name="previsao"),
    path("ranking/", views.ranking_view, name="ranking"),
    path("cron/atualizar/", views.cron_atualizar, name="cron_atualizar"),
    path("", views.dashboard, name="dashboard"),
    path("pico/<int:pico_id>/", views.dashboard, name="dashboard_pico"),
    path("api/relatos/", views.api_relatos, name="api_relatos"),
    path("api/relatos/criar/", views.api_criar_relato, name="api_criar_relato"),
    path("api/relatos/<int:relato_id>/curtir/", views.api_curtir_relato, name="api_curtir_relato"),
    path("api/relatos/<int:relato_id>/comentar/", views.api_comentar_relato, name="api_comentar_relato"),
    path("api/perfil/", views.api_perfil_atleta, name="api_perfil_atleta"),
    path("api/perfil/detalhes/", views.api_perfil_detalhes, name="api_perfil_detalhes"),
    path("api/ranking/", views.api_ranking_riders, name="api_ranking_riders"),
    path("api/comunidade/", views.api_comunidade_hub, name="api_comunidade_hub"),
    path("api/desafios/<int:desafio_id>/participar/", views.api_participar_desafio, name="api_participar_desafio"),
    path("api/grupos/criar/", views.api_criar_grupo, name="api_criar_grupo"),
    path("api/grupos/<int:grupo_id>/alternar/", views.api_alternar_grupo, name="api_alternar_grupo"),
    path("api/grupos/<int:grupo_id>/chat/", views.api_grupo_chat, name="api_grupo_chat"),
    path("api/treinos/criar/", views.api_criar_convite_treino, name="api_criar_convite_treino"),
    path("api/treinos/<int:convite_id>/confirmar/", views.api_confirmar_treino, name="api_confirmar_treino"),
]
