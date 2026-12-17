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
            default=1.5,
            help="Pausa em segundos entre cada pico atualizado (padrao: 1.5).",
        )

    def handle(self, *args, **options) -> None:
        dias: int = options["dias"]
        pico_id: int | None = options["pico_id"]
        ambiente: str | None = options["ambiente"]
        pausa: float = options["pausa"]

        if dias < 1:
            raise CommandError("O parametro --dias deve ser maior ou igual a 1.")
        if pausa < 0:
            raise CommandError("O parametro --pausa deve ser maior ou igual a 0.")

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
        interrompido_por_429 = False

        for idx, pico in enumerate(picos):
            if idx > 0 and pausa > 0:
                time.sleep(pausa)
            try:
                qtd = atualizar_previsao_pico(pico, dias=dias)
                total_geral += qtd
                self.stdout.write(
                    self.style.SUCCESS(
                        f"[{pico.ambiente}] {pico.nome} (ID {pico.pk}): {qtd} horas atualizadas."
                    )
                )
            except OpenMeteoRateLimitError as exc:
                falhas += 1
                interrompido_por_429 = True
                self.stderr.write(
                    self.style.ERROR(
                        f"Rate limit (429) ao atualizar {pico.nome} (ID {pico.pk}): {exc}. "
                        "Interrompendo o restante da rodada para evitar agravar o bloqueio."
                    )
                )
                break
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

        if falhas and falhas == len(picos) and not interrompido_por_429:
            raise CommandError("Falha ao atualizar todos os picos selecionados.")