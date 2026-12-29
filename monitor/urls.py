from django.urls import path

from monitor import views

app_name = "monitor"

urlpatterns = [
    path("", views.previsao_view, name="previsao"),
    path("pico/<slug:slug>/", views.pico_detalhe, name="pico_detalhe"),
    path("estado/<str:sigla>/", views.estado_detalhe, name="estado_detalhe"),
    path("estado/<str:sigla>/<slug:cidade_slug>/", views.cidade_detalhe, name="cidade_detalhe"),
    path("api/picos/", views.api_picos, name="api_picos"),
    path("perfil/", views.editar_perfil, name="perfil"),
    path("historico/", views.historico_checkins, name="historico"),
    path("checkin/", views.registrar_checkin, name="checkin"),
    path("checkin/<int:checkin_id>/reagir/", views.reagir_checkin, name="reagir_checkin"),
    path("mural/", views.mural_bora, name="mural"),
    path("mural/<int:post_id>/bora/", views.confirmar_bora, name="confirmar_bora"),
    path("feed/", views.feed_tarefas, name="feed"),
    path("tarefas/<int:tarefa_id>/concluir/", views.concluir_tarefa, name="concluir_tarefa"),
    path("rankings/", views.rankings_view, name="rankings"),
    path("cron/atualizar/", views.cron_atualizar_previsoes, name="cron_atualizar"),
    path("sair/", views.logout_view, name="logout"),
]