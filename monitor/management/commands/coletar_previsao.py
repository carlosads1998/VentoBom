from django.core.management.base import BaseCommand

from monitor.models import Pico, PrevisaoHoraria
from monitor.services.open_meteo import buscar_previsao_pico
from monitor.services.score_engine import calcular_score_hora


class Command(BaseCommand):
    help = "Coleta previsoes da Open-Meteo, calcula o score horario e salva no banco."

    def add_arguments(self, parser):
        parser.add_argument("--dias", type=int, default=3, help="Quantidade de dias de previsao (padrao: 3)")

    def handle(self, *args, **options):
        dias = options["dias"]
        picos = Pico.objects.filter(ativo=True)

        if not picos.exists():
            self.stdout.write(self.style.WARNING("Nenhum pico ativo encontrado. Cadastre um pico antes de coletar."))
            return

        total_salvos = 0

        for pico in picos:
            registros = buscar_previsao_pico(pico.latitude, pico.longitude, dias=dias)

            for item in registros:
                resultado = calcular_score_hora(pico, item)

                PrevisaoHoraria.objects.update_or_create(
                    pico=pico,
                    data_hora=item["data_hora"],
                    defaults={
                        "swell_altura_m": item["swell_altura_m"],
                        "swell_periodo_s": item["swell_periodo_s"],
                        "swell_direcao_graus": item["swell_direcao_graus"],
                        "vento_velocidade_nos": item["vento_velocidade_nos"],
                        "vento_rajada_nos": item["vento_rajada_nos"],
                        "vento_direcao_graus": item["vento_direcao_graus"],
                        "indice_uv": item["indice_uv"],
                        "cobertura_nuvens_pct": item["cobertura_nuvens_pct"],
                        "divergencia_modelos_pct": item["divergencia_modelos_pct"],
                        "score": resultado.score,
                    },
                )
                total_salvos += 1

            self.stdout.write(self.style.SUCCESS(f"Pico '{pico.nome}': {len(registros)} registros processados."))

        self.stdout.write(self.style.SUCCESS(f"Concluido. Total de registros salvos/atualizados: {total_salvos}"))