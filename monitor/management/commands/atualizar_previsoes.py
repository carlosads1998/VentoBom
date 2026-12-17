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
            default=4.0,
            help="Pausa base em segundos entre cada pico atualizado (padrao: 4.0).",
        )
        parser.add_argument(
            "--fator-erro",
            type=float,
            default=2.0,
            help="Multiplicador de pausa apos rate limit (429) (padrao: 2.0).",
        )
        parser.add_argument(
            "--max-falhas-seguidas",
            type=int,
            default=5,
            help="Cancela o restante da rodada apos N falhas consecutivas (padrao: 5).",
        )
        parser.add_argument(
            "--tentativas",
            type=int,
            default=2,
            help="Numero maximo de tentativas por pico antes de marcar falha (padrao: 2).",
        )
        parser.add_argument(
            "--offset",
            type=int,
            default=0,
            help="Pula os N primeiros picos da consulta (padrao: 0).",
        )
        parser.add_argument(
            "--limite",
            type=int,
            default=None,
            help="Limita a quantidade de picos processados na rodada.",
        )

    def handle(self, *args, **options) -> None:
        dias: int = options["dias"]
        pico_id: int | None = options["pico_id"]
        ambiente: str | None = options["ambiente"]
        pausa: float = options["pausa"]
        fator_erro: float = options["fator_erro"]
        max_falhas_seguidas: int = options["max_falhas_seguidas"]
        tentativas: int = options["tentativas"]
        offset: int = options["offset"]
        limite: int | None = options["limite"]

        if dias < 1:
            raise CommandError("O parametro --dias deve ser maior ou igual a 1.")
        if pausa < 0:
            raise CommandError("O parametro --pausa deve ser maior ou igual a 0.")
        if fator_erro < 1:
            raise CommandError("O parametro --fator-erro deve ser maior ou igual a 1.0.")
        if max_falhas_seguidas < 1:
            raise CommandError("O parametro --max-falhas-seguidas deve ser maior ou igual a 1.")
        if tentativas < 1:
            raise CommandError("O parametro --tentativas deve ser maior ou igual a 1.")
        if offset < 0:
            raise CommandError("O parametro --offset deve ser maior ou igual a 0.")
        if limite is not None and limite < 1:
            raise CommandError("O parametro --limite deve ser maior ou igual a 1.")

        qs = Pico.objects.all().order_by("id")
        if pico_id is not None:
            qs = qs.filter(pk=pico_id)
        if ambiente is not None:
            qs = qs.filter(ambiente=ambiente)

        picos = list(qs[offset : offset + limite] if limite is not None else qs[offset:])
        if not picos:
            self.stdout.write(self.style.WARNING("Nenhum pico encontrado para atualizar."))
            return

        total_geral = 0
        falhas = 0
        falhas_seguidas = 0
        pausa_atual = pausa
        cancelado = False
        ultimo_indice = -1

        for idx, pico in enumerate(picos):
            ultimo_indice = idx
            if idx > 0 and pausa_atual > 0:
                time.sleep(pausa_atual)

            sucesso = False
            erro_final: Exception | None = None
            eh_rate_limit = False

            for tentativa in range(1, tentativas + 1):
                try:
                    qtd = atualizar_previsao_pico(pico, dias=dias)
                    total_geral += qtd
                    falhas_seguidas = 0
                    pausa_atual = pausa
                    sucesso = True
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"[{pico.ambiente}] {pico.nome} (ID {pico.pk}): {qtd} horas atualizadas."
                        )
                    )
                    break
                except OpenMeteoRateLimitError as exc:
                    erro_final = exc
                    eh_rate_limit = True
                    break  # Nao insiste imediatamente em 429
                except Exception as exc:
                    erro_final = exc
                    if tentativa < tentativas:
                        self.stderr.write(
                            self.style.WARNING(
                                f"Tentativa {tentativa}/{tentativas} falhou em {pico.nome} (ID {pico.pk}): {exc}. "
                                "Aguardando 3.0s para tentar novamente..."
                            )
                        )
                        time.sleep(3.0)

            if not sucesso:
                falhas += 1
                falhas_seguidas += 1
                if eh_rate_limit:
                    pausa_atual = max(pausa_atual * fator_erro, pausa + 10.0)
                    self.stderr.write(
                        self.style.WARNING(
                            f"Rate limit (429) em {pico.nome} (ID {pico.pk}): {erro_final}. "
                            f"Proxima pausa aumentada para {pausa_atual:.1f}s "
                            f"(falhas seguidas: {falhas_seguidas}/{max_falhas_seguidas})."
                        )
                    )
                else:
                    # Timeout/erro de rede nao dobra a pausa global
                    pausa_atual = pausa
                    self.stderr.write(
                        self.style.ERROR(
                            f"Erro ao atualizar {pico.nome} (ID {pico.pk}): {erro_final}. "
                            f"(falhas seguidas: {falhas_seguidas}/{max_falhas_seguidas})."
                        )
                    )

            if falhas_seguidas >= max_falhas_seguidas:
                restantes = len(picos) - (idx + 1)
                cancelado = True
                self.stderr.write(
                    self.style.ERROR(
                        f"Cancelando rodada: {falhas_seguidas} falhas consecutivas atingidas "
                        f"({restantes} pico(s) restante(s) ignorado(s))."
                    )
                )
                break

        tentados = (ultimo_indice + 1) if cancelado else len(picos)
        atualizados = max(0, tentados - falhas)
        status_extra = " [CANCELADO POR FALHAS CONSECUTIVAS]" if cancelado else ""
        self.stdout.write(
            f"Resumo{status_extra}: {atualizados}/{len(picos)} "
            f"picos atualizados, {total_geral} registros horarios processados, {falhas} falha(s)."
        )

        if falhas and falhas == tentados:
            raise CommandError("Falha ao atualizar os picos executados na rodada.")