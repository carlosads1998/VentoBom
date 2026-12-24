from __future__ import annotations

from datetime import timedelta
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import models
from django.utils import timezone

from monitor.models import Pico
from monitor.services.previsao import OpenMeteoRateLimitError, atualizar_previsao_pico


def _buscar_model_previsao() -> type[models.Model] | None:
    try:
        from monitor import models as monitor_models
    except Exception:
        return None

    for nome in ("PrevisaoHoraria", "PrevisaoHora", "Previsao"):
        modelo = getattr(monitor_models, nome, None)
        if modelo is not None:
            return modelo
    return None


def _cobertura_janela_horas(pico: Pico, dias: int) -> tuple[int, bool, str]:
    """
    Retorna (qtd_horas_na_janela, horizonte_ok, motivo).
    Exige registros suficientes E alcance ate pelo menos (dias - 1) dias a frente.
    """
    modelo = _buscar_model_previsao()
    if modelo is None:
        return 0, False, "model-nao-encontrado"

    nomes_campos = {f.name for f in modelo._meta.get_fields()}
    campo_data = next(
        (c for c in ("data_hora", "timestamp", "horario", "data") if c in nomes_campos),
        None,
    )
    if not campo_data:
        return 0, False, "campo-data-nao-encontrado"

    agora = timezone.now()
    inicio = agora - timedelta(hours=1)
    fim = agora + timedelta(days=dias)
    horizonte_minimo = agora + timedelta(days=max(0, dias - 1))

    qs = modelo.objects.filter(
        pico=pico,
        **{f"{campo_data}__gte": inicio, f"{campo_data}__lte": fim},
    )
    qtd = qs.count()
    max_dt = qs.aggregate(models.Max(campo_data))[f"{campo_data}__max"]
    horizonte_ok = max_dt is not None and max_dt >= horizonte_minimo
    return qtd, horizonte_ok, "ok"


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
            default=2.0,
            help="Pausa base em segundos entre cada pico atualizado (padrao: 2.0).",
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
            default=0,
            help="Cancela apos N falhas consecutivas; 0 nao cancela a rodada (padrao: 0).",
        )
        parser.add_argument(
            "--tentativas",
            type=int,
            default=2,
            help="Numero maximo de tentativas por pico antes de pular para o proximo (padrao: 2).",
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
        parser.add_argument(
            "--sem-cache",
            action="store_true",
            default=False,
            help="Ignora o cache do Open-Meteo e forca nova consulta na API.",
        )
        parser.add_argument(
            "--pular-completos",
            action="store_true",
            default=False,
            help="Pula picos que ja possuem cobertura horaria suficiente para a janela de --dias.",
        )
        parser.add_argument(
            "--forcar",
            action="store_true",
            default=False,
            help="Ignora --pular-completos e reprocessa os picos mesmo com janela completa.",
        )
        parser.add_argument(
            "--min-horas-cobertura",
            type=int,
            default=None,
            help="Minimo de horas futuras no banco para considerar o pico completo (padrao: dias*24 - 8).",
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
        sem_cache: bool = options["sem_cache"]
        usar_cache: bool = not sem_cache
        pular_completos: bool = options["pular_completos"] and not options["forcar"]
        min_horas_cobertura: int | None = options["min_horas_cobertura"]

        if dias < 1:
            raise CommandError("O parametro --dias deve ser maior ou igual a 1.")
        if pausa < 0:
            raise CommandError("O parametro --pausa deve ser maior ou igual a 0.")
        if fator_erro < 1:
            raise CommandError("O parametro --fator-erro deve ser maior ou igual a 1.0.")
        if max_falhas_seguidas < 0:
            raise CommandError("O parametro --max-falhas-seguidas deve ser maior ou igual a 0.")
        if tentativas < 1:
            raise CommandError("O parametro --tentativas deve ser maior ou igual a 1.")
        if offset < 0:
            raise CommandError("O parametro --offset deve ser maior ou igual a 0.")
        if limite is not None and limite < 1:
            raise CommandError("O parametro --limite deve ser maior ou igual a 1.")
        if min_horas_cobertura is not None and min_horas_cobertura < 1:
            raise CommandError("O parametro --min-horas-cobertura deve ser maior ou igual a 1.")

        alvo_horas = (
            min_horas_cobertura
            if min_horas_cobertura is not None
            else max(1, dias * 24 - 8)
        )

        qs = Pico.objects.all().order_by("id")
        if pico_id is not None:
            qs = qs.filter(pk=pico_id)
        if ambiente is not None:
            qs = qs.filter(ambiente=ambiente)

        picos = list(qs[offset : offset + limite] if limite is not None else qs[offset:])
        if not picos:
            self.stdout.write(self.style.WARNING("Nenhum pico encontrado para atualizar."))
            return

        aviso_skip_emitido = False
        total_geral = 0
        pulados = 0
        falhas = 0
        falhas_seguidas = 0
        pausa_atual = pausa
        cancelado = False
        ultimo_indice = -1

        for idx, pico in enumerate(picos):
            ultimo_indice = idx

            if pular_completos:
                horas_cobertas, horizonte_ok, motivo = _cobertura_janela_horas(pico, dias=dias)
                if motivo != "ok" and not aviso_skip_emitido:
                    aviso_skip_emitido = True
                    self.stderr.write(
                        self.style.WARNING(
                            f"Aviso: checagem de cobertura indisponivel ({motivo}); seguindo com atualizacao."
                        )
                    )
                elif horas_cobertas >= alvo_horas and horizonte_ok:
                    pulados += 1
                    self.stdout.write(
                        f"[{pico.ambiente}] {pico.nome} (ID {pico.pk}): "
                        f"ja possui {horas_cobertas}h na janela de {dias}d (alvo {alvo_horas}h), pulando."
                    )
                    continue

            if idx > 0 and pausa_atual > 0:
                time.sleep(pausa_atual)

            sucesso = False
            erro_final: Exception | None = None
            eh_rate_limit = False

            for tentativa in range(1, tentativas + 1):
                try:
                    qtd = atualizar_previsao_pico(pico, dias=dias, usar_cache=usar_cache)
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
                    break
                except Exception as exc:
                    erro_final = exc
                    if tentativa < tentativas:
                        self.stderr.write(
                            self.style.WARNING(
                                f"Tentativa {tentativa}/{tentativas} falhou em {pico.nome} (ID {pico.pk}): {exc}. "
                                "Aguardando 1.5s para tentar novamente..."
                            )
                        )
                        time.sleep(1.5)

            if not sucesso:
                falhas += 1
                falhas_seguidas += 1
                if eh_rate_limit:
                    pausa_atual = min(max(pausa_atual * fator_erro, pausa + 5.0), 15.0)
                    self.stderr.write(
                        self.style.WARNING(
                            f"Rate limit (429) em {pico.nome} (ID {pico.pk}): {erro_final}. "
                            f"Pulando para o proximo pico (proxima pausa: {pausa_atual:.1f}s)."
                        )
                    )
                else:
                    pausa_atual = pausa
                    self.stderr.write(
                        self.style.ERROR(
                            f"Falha apos {tentativas} tentativa(s) em {pico.nome} (ID {pico.pk}): {erro_final}. "
                            "Pulando para o proximo pico."
                        )
                    )

            if max_falhas_seguidas > 0 and falhas_seguidas >= max_falhas_seguidas:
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
        atualizados = max(0, tentados - falhas - pulados)
        status_extra = " [CANCELADO POR FALHAS CONSECUTIVAS]" if cancelado else ""
        self.stdout.write(
            f"Resumo{status_extra}: {atualizados} atualizados, {pulados} pulados, "
            f"{falhas} falha(s) (de {len(picos)} no lote), {total_geral} registros horarios processados."
        )

        if falhas and falhas == (tentados - pulados):
            raise CommandError("Falha ao atualizar os picos executados na rodada.")