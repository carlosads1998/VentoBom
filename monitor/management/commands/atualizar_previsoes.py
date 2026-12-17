from __future__ import annotations

import time

from django.core.management.base import BaseCommand, CommandError

from monitor.models import Pico
from monitor.services.previsao import OpenMeteoRateLimitError, atualizar_previsao_pico


class Command(BaseCommand):
    help = "Atualiza as previsoes horarias e scores por modalidade dos picos monitorados."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dias",
            type=int,
            default=3,
            help="Quantidade de dias de previsao a buscar (padrao: 3).",
        )
        parser.add_argument(
            "--pico-id",
            type=int,
            default=None,
            help="Atualiza apenas o pico com o ID informado.",
        )
        parser.add_argument(
            "--ambiente",
            type=str,
            choices=("MAR", "LAGOA"),
            default=None,
            help="Filtra os picos por ambiente (MAR ou LAGOA).",
        )
        parser.add_argument(
            "--pausa",
            type=float,
            default=8.0,
            help="Pausa base em segundos entre cada pico atualizado (padrao: 8.0).",
        )
        parser.add_argument(
            "--backoff-429",
            type=float,
            default=20.0,
            help="Espera em segundos ao encontrar HTTP 429 antes de nova tentativa (padrao: 20.0).",
        )

    def handle(self, *args, **options) -> None:
        dias: int = options["dias"]
        pico_id: int | None = options["pico_id"]
        ambiente: str | None = options["ambiente"]
        pausa: float = options["pausa"]
        backoff_429: float = options["backoff_429"]

        if dias < 1:
            raise CommandError("O parametro --dias deve ser maior ou igual a 1.")
        if pausa < 0:
            raise CommandError("O parametro --pausa deve ser maior ou igual a 0.")
        if backoff_429 < 0:
            raise CommandError("O parametro --backoff-429 deve ser maior ou igual a 0.")

        qs = Pico.objects.all().order_by("id")
        if pico_id is not None:
            qs = qs.filter(pk=pico_id)
        if ambiente is not None:
            qs = qs.filter(ambiente=ambiente)

        picos = list(qs)
        if not picos:
            self.stdout.write(self.style.WARNING("Nenhum pico encontrado para atualizar."))
            return

        total_geral = 0
        falhas = 0
        pausa_atual = pausa

        for idx, pico in enumerate(picos):
            if idx > 0 and pausa_atual > 0:
                time.sleep(pausa_atual)

            try:
                qtd = atualizar_previsao_pico(pico, dias=dias)
                total_geral += qtd
                pausa_atual = pausa
                self.stdout.write(
                    self.style.SUCCESS(
                        f"[{pico.ambiente}] {pico.nome} (ID {pico.pk}): {qtd} horas atualizadas."
                    )
                )
            except OpenMeteoRateLimitError as exc:
                self.stderr.write(
                    self.style.WARNING(
                        f"Rate limit (429) em {pico.nome} (ID {pico.pk}): {exc}. "
                        f"Aguardando {backoff_429:.0f}s para tentar novamente..."
                    )
                )
                if backoff_429 > 0:
                    time.sleep(backoff_429)

                try:
                    qtd = atualizar_previsao_pico(pico, dias=dias)
                    total_geral += qtd
                    pausa_atual = max(pausa, 12.0)
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"[{pico.ambiente}] {pico.nome} (ID {pico.pk}): "
                            f"{qtd} horas atualizadas apos backoff."
                        )
                    )
                except Exception as exc_retry:
                    falhas += 1
                    pausa_atual = max(pausa * 1.5, 12.0)
                    self.stderr.write(
                        self.style.ERROR(
                            f"Falha apos 429 em {pico.nome} (ID {pico.pk}): {exc_retry}"
                        )
                    )
            except Exception as exc:
                falhas += 1
                self.stderr.write(
                    self.style.ERROR(
                        f"Erro ao atualizar {pico.nome} (ID {pico.pk}): {exc}"
                    )
                )

        self.stdout.write(
            f"Resumo: {len(picos) - falhas}/{len(picos)} picos atualizados, "
            f"{total_geral} registros horarios processados, {falhas} falha(s)."
        )

        if falhas and falhas == len(picos):
            raise CommandError("Falha ao atualizar todos os picos selecionados.")