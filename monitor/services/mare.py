from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Literal

from django.utils import timezone

from monitor.models import ExtremoMare, Pico

TendenciaMare = Literal["ENCHENDO", "CHEIA", "VAZANDO", "SECA"]

# Período médio do constituinte lunar semidiurno principal M2 em horas (~12h25min)
PERIODO_M2_HORAS = 12.4206
# Janela ao redor do horário exato de um extremo para classificar como CHEIA ou SECA
TOLERANCIA_EXTREMO_MINUTOS = 25


@dataclass(frozen=True)
class LeituraMare:
    altura_m: Decimal
    tendencia: TendenciaMare
    fonte: str  # "CHM_COSSENO" ou "HARMONICO_M2"


def _arredondar_2(valor: float | Decimal) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _classificar_tendencia(
    dt_alvo: datetime,
    dt_anterior: datetime,
    altura_anterior: float,
    dt_proximo: datetime,
    altura_proximo: float,
) -> TendenciaMare:
    dist_anterior_min = abs((dt_alvo - dt_anterior).total_seconds()) / 60.0
    dist_proximo_min = abs((dt_proximo - dt_alvo).total_seconds()) / 60.0

    if dist_anterior_min <= TOLERANCIA_EXTREMO_MINUTOS:
        return "CHEIA" if altura_anterior >= altura_proximo else "SECA"
    if dist_proximo_min <= TOLERANCIA_EXTREMO_MINUTOS:
        return "CHEIA" if altura_proximo >= altura_anterior else "SECA"

    return "ENCHENDO" if altura_proximo > altura_anterior else "VAZANDO"


def _interpolar_cossenoidal(
    dt_alvo: datetime,
    ext_anterior: ExtremoMare,
    ext_proximo: ExtremoMare,
) -> LeituraMare:
    t0 = ext_anterior.data_hora
    t1 = ext_proximo.data_hora
    h0 = float(ext_anterior.altura_metros)
    h1 = float(ext_proximo.altura_metros)

    duracao_total = (t1 - t0).total_seconds()
    if duracao_total <= 0:
        altura = _arredondar_2(h0)
        return LeituraMare(altura_m=altura, tendencia="CHEIA", fonte="CHM_COSSENO")

    fracao = max(0.0, min(1.0, (dt_alvo - t0).total_seconds() / duracao_total))
    # Curva cossenoidal suave entre o extremo anterior (fracao=0 -> h0) e próximo (fracao=1 -> h1)
    fator_suave = 0.5 * (1.0 - math.cos(math.pi * fracao))
    altura_interp = h0 + (h1 - h0) * fator_suave

    tendencia = _classificar_tendencia(dt_alvo, t0, h0, t1, h1)
    return LeituraMare(
        altura_m=_arredondar_2(altura_interp),
        tendencia=tendencia,
        fonte="CHM_COSSENO",
    )


def _calcular_fallback_harmonico(pico: Pico, dt_alvo: datetime) -> LeituraMare:
    """Fallback harmônico semidiurno M2 calibrado para referência de maré."""
    amplitude_pico = max(0.3, float(pico.amplitude_media_fallback or Decimal("1.50")))
    semi_amplitude = amplitude_pico / 2.0
    nivel_base = 0.65

    # Referência astronômica estável em UTC para fase contínua
    epoca_ref = datetime(2026, 1, 1, 0, 0, tzinfo=dt_timezone.utc)
    dt_utc = dt_alvo.astimezone(dt_timezone.utc)
    horas_desde_epoca = (dt_utc - epoca_ref).total_seconds() / 3600.0

    # Ciclo sinódico lunar (~29.53 dias) modula amplitude entre quadratura (~0.80) e sizígia (~1.20)
    ciclo_lunar_rad = 2.0 * math.pi * (horas_desde_epoca / (29.53059 * 24.0))
    modulacao = 1.0 + 0.20 * math.cos(ciclo_lunar_rad)

    fase_m2 = 2.0 * math.pi * (horas_desde_epoca / PERIODO_M2_HORAS)
    fator_onda = 0.5 * (1.0 + math.cos(fase_m2))
    altura_atual = nivel_base + (semi_amplitude * modulacao) * fator_onda

    dt_mais_15m = dt_utc + timedelta(minutes=15)
    horas_fut = (dt_mais_15m - epoca_ref).total_seconds() / 3600.0
    fase_m2_fut = 2.0 * math.pi * (horas_fut / PERIODO_M2_HORAS)
    fator_onda_fut = 0.5 * (1.0 + math.cos(fase_m2_fut))
    altura_fut = nivel_base + (semi_amplitude * modulacao) * fator_onda_fut

    nivel_referencia = nivel_base + (semi_amplitude * 0.5)
    delta_15m = altura_fut - altura_atual
    if abs(delta_15m) < 0.015:
        tendencia: TendenciaMare = "CHEIA" if altura_atual >= nivel_referencia else "SECA"
    elif delta_15m > 0:
        tendencia = "ENCHENDO"
    else:
        tendencia = "VAZANDO"

    return LeituraMare(
        altura_m=_arredondar_2(max(0.0, altura_atual)),
        tendencia=tendencia,
        fonte="HARMONICO_M2",
    )


def calcular_mare_para_pico(pico: Pico, data_hora: datetime) -> LeituraMare | None:
    """
    Calcula altura e tendência da maré para um pico em `data_hora`.
    Retorna None se o pico não for do ambiente 'MAR'.
    """
    if pico.ambiente != "MAR":
        return None

    tz = timezone.get_current_timezone()
    dt_local = (
        timezone.make_aware(data_hora, tz)
        if timezone.is_naive(data_hora)
        else data_hora.astimezone(tz)
    )

    if pico.porto_referencia_id:
        deslocamento = timedelta(minutes=pico.defasagem_minutos or 0)
        # Compensamos a defasagem do pico para consultar os extremos do porto de referência
        dt_porto = dt_local - deslocamento
        janela_inicio = dt_porto - timedelta(hours=18)
        janela_fim = dt_porto + timedelta(hours=18)

        extremos = list(
            ExtremoMare.objects.filter(
                porto_id=pico.porto_referencia_id,
                data_hora__gte=janela_inicio,
                data_hora__lte=janela_fim,
            ).order_by("data_hora")
        )

        ext_anterior = None
        ext_proximo = None

        for ext in extremos:
            ext_local = ext.data_hora.astimezone(tz) + deslocamento
            if ext_local <= dt_local:
                ext_anterior = ext
            elif ext_local > dt_local and ext_proximo is None:
                ext_proximo = ext
                break

        if ext_anterior and ext_proximo:
            anterior_ajustado = ExtremoMare(
                porto=ext_anterior.porto,
                data_hora=ext_anterior.data_hora.astimezone(tz) + deslocamento,
                altura_metros=ext_anterior.altura_metros,
                tipo=ext_anterior.tipo,
            )
            proximo_ajustado = ExtremoMare(
                porto=ext_proximo.porto,
                data_hora=ext_proximo.data_hora.astimezone(tz) + deslocamento,
                altura_metros=ext_proximo.altura_metros,
                tipo=ext_proximo.tipo,
            )
            return _interpolar_cossenoidal(dt_local, anterior_ajustado, proximo_ajustado)

    return _calcular_fallback_harmonico(pico, dt_local)