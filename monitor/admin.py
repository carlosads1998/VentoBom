from django.contrib import admin
from .models import AnuncioTrip


@admin.register(AnuncioTrip)
class AnuncioTripAdmin(admin.ModelAdmin):
    list_display = (
        "titulo",
        "categoria",
        "cidade_origem",
        "data_partida",
        "duracao_dias",
        "preco_estimado",
        "destaque",
        "ativo",
    )
    list_filter = ("categoria", "ativo", "destaque")
    search_fields = ("titulo", "estadia_resumo", "autor__username")
    filter_horizontal = ("picos_rota",)