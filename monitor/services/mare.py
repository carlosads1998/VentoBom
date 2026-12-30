from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, ROUND_HALF_UP
import logging
import math
from typing import Literal

from django.utils import timezone

from monitor.models import ExtremoMare, Pico

logger = logging.getLogger(__name__)

TendenciaMare = Literal["ENCHENDO", "CHEIA", "VAZANDO", "SECA"]

# Período médio do constituinte lunar semidiurno principal M2 em horas (~12h25min)
PERIODO_M2_HORAS = 12.4206
# Janela ao redor do horário exato de um extremo para classificar como CHEIA ou SECA
TOLERANCIA_EXTREMO_MINUTOS = 12
# Distância mínima entre extremos consecutivos para evitar platô/duplicata
MIN_HORAS_ENTRE_EXTREMOS = 3.0
# Fator multiplicador opcional de amplitude por nome de pico (ex.: {"cumbuco": 1.0})
FATOR_AMPLITUDE_MARE_POR_PICO: dict[str, float] = {}
# Margem base para buscar extremos ao redor do instante deslocado
MARGEM_EXTREMOS_HORAS = 24
# Limite simples de entradas em memória para evitar crescimento indefinido em lotes longos
_MAX_CACHE_EXTREMOS = 512

# Cache local por (porto_id, defasagem_minutos, tz_nome, janela_inicio_utc, janela_fim_utc)
_CACHE_EXTREMOS: dict[tuple[int, int, str, str, str], list[tuple[datetime, float]]] = {}
# Evita spam de logs repetitivos para o mesmo pico/bloco em lotes grandes
_LOG_FALLBACK_VISTO: set[tuple[int, str, str]] = set()
_MAX_LOG_FALLBACK = 2048


@dataclass(frozen=True)
class LeituraMare:
    altura_m: Decimal
    tendencia: TendenciaMare
    fonte: str  # "CHM_COSSENO" ou "HARMONICO_M2"


def limpar_cache_mare() -> None:
    """Limpa o cache local de extremos de maré e o controle de logs de fallback."""
    _CACHE_EXTREMOS.clear()
    _LOG_FALLBACK_VISTO.clear()


def _arredondar_2(valor: float | Decimal) -> Decimal:
    if isinstance(valor, Decimal):
        return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Decimal(f"{valor:.6f}").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _garantir_aware(dt: datetime, tz) -> datetime:
    if timezone.is_naive(dt):
        return timezone.make_aware(dt, tz)
    return dt.astimezone(tz)


def _resolver_timezone_chave(tz) -> str:
    chave = getattr(tz, "key", None)
    if isinstance(chave, str) and chave.strip():
        return chave.strip()
    zone = getattr(tz, "zone", None)
    if isinstance(zone, str) and zone.strip():
        return zone.strip()
    return str(tz)


def _fator_amplitude_pico(pico: Pico) -> float:
    chave = (pico.nome or "").strip().lower()
    fator = FATOR_AMPLITUDE_MARE_POR_PICO.get(chave, 1.0)
    return fator if fator > 0 else 1.0


def _deduplicar_extremos_ordenados(
    extremos: list[tuple[datetime, float]],
    min_horas: float = MIN_HORAS_ENTRE_EXTREMOS,
) -> list[tuple[datetime, float]]:
    """
    Remove extremos muito próximos no tempo (platô/duplicata), mantendo o mais
    extremo dentro da janela local (menor em vale, maior em pico).
    """
    if len(extremos) <= 1:
        return extremos

    ordenados = sorted(extremos, key=lambda item: item[0])
    resultado: list[tuple[datetime, float]] = [ordenados[0]]

    for idx, (dt_atual, h_atual) in enumerate(ordenados[1:], start=1):
        dt_prev, h_prev = resultado[-1]
        diff_horas = abs((dt_atual - dt_prev).total_seconds()) / 3600.0
        if diff_horas >= min_horas:
            resultado.append((dt_atual, h_atual))
            continue

        eh_vale = False
        if len(resultado) >= 2:
            _, h_antes = resultado[-2]
            if h_prev <= h_antes and h_atual <= h_antes:
                eh_vale = True
        elif idx + 1 < len(ordenados):
            _, h_depois = ordenados[idx + 1]
            if h_prev < h_depois and h_atual < h_depois:
                eh_vale = True

        if eh_vale:
            if h_atual < h_prev:
                resultado[-1] = (dt_atual, h_atual)
        else:
            if h_atual > h_prev:
                resultado[-1] = (dt_atual, h_atual)

    return resultado


def _selecionar_par_alternado(
    extremos_ordenados: list[tuple[datetime, float]],
    dt_local: datetime,
) -> tuple[tuple[datetime, float], tuple[datetime, float]] | None:
    """
    Seleciona o par (ext_anterior, ext_proximo) ao redor de dt_local e, quando
    possível, evita dois extremos consecutivos do mesmo tipo (platô residual).
    """
    idx_anterior = -1
    for i, (dt_ext, _) in enumerate(extremos_ordenados):
        if dt_ext <= dt_local:
            idx_anterior = i
        else:
            break

    if idx_anterior < 0 or idx_anterior + 1 >= len(extremos_ordenados):
        return None

    ext_anterior = extremos_ordenados[idx_anterior]
    ext_proximo = extremos_ordenados[idx_anterior + 1]

    # Se houver um extremo ainda mais anterior com sentido oposto e altura mais coerente,
    # mantém o par imediato (já deduplicado) mas garante consistência de ordem.
    if idx_anterior >= 1:
        dt_prev2, h_prev2 = extremos_ordenados[idx_anterior - 1]
        _, h_prev1 = ext_anterior
        _, h_next1 = ext_proximo
        mesmo_sentido_subida = (h_prev1 > h_prev2) and (h_next1 > h_prev1)
        mesmo_sentido_descida = (h_prev1 < h_prev2) and (h_next1 < h_prev1)
        if (mesmo_sentido_subida or mesmo_sentido_descida) and (dt_local - dt_prev2).total_seconds() <= 14 * 3600:
            # Em caso de anomalia de série, ainda usa o par mais próximo para não perder o slot
            return ext_anterior, ext_proximo

    return ext_anterior, ext_proximo


def _classificar_tendencia(
    dt_alvo: datetime,
    dt_anterior: datetime,
    altura_anterior: float,
    dt_proximo: datetime,
    altura_proximo: float,
    nivel_medio_referencia: float | None = None,
) -> TendenciaMare:
    dist_anterior_min = abs((dt_alvo - dt_anterior).total_seconds()) / 60.0
    dist_proximo_min = abs((dt_proximo - dt_alvo).total_seconds()) / 60.0

    if dist_anterior_min <= TOLERANCIA_EXTREMO_MINUTOS:
        return "CHEIA" if altura_anterior >= altura_proximo else "SECA"
    if dist_proximo_min <= TOLERANCIA_EXTREMO_MINUTOS:
        return "CHEIA" if altura_proximo >= altura_anterior else "SECA"

    if math.isclose(altura_anterior, altura_proximo, abs_tol=1e-6):
        if nivel_medio_referencia is not None:
            return "CHEIA" if altura_anterior >= nivel_medio_referencia else "SECA"
        return "CHEIA"

    return "ENCHENDO" if altura_proximo > altura_anterior else "VAZANDO"


def _interpolar_cossenoidal(
    dt_alvo: datetime,
    t0: datetime,
    h0: float,
    t1: datetime,
    h1: float,
    fator_amplitude: float = 1.0,
) -> LeituraMare:
    h0_cal = h0 * fator_amplitude
    h1_cal = h1 * fator_amplitude
    duracao_total = (t1 - t0).total_seconds()
    if duracao_total <= 0:
        return LeituraMare(altura_m=_arredondar_2(h0_cal), tendencia="CHEIA", fonte="CHM_COSSENO")

    if math.isclose(h0_cal, h1_cal, abs_tol=1e-6):
        return LeituraMare(altura_m=_arredondar_2(h0_cal), tendencia="CHEIA", fonte="CHM_COSSENO")

    fracao = max(0.0, min(1.0, (dt_alvo - t0).total_seconds() / duracao_total))
    fator_suave = 0.5 * (1.0 - math.cos(math.pi * fracao))
    altura_interp = h0_cal + (h1_cal - h0_cal) * fator_suave

    nivel_medio = (h0_cal + h1_cal) / 2.0
    tendencia = _classificar_tendencia(dt_alvo, t0, h0_cal, t1, h1_cal, nivel_medio)
    return LeituraMare(
        altura_m=_arredondar_2(altura_interp),
        tendencia=tendencia,
        fonte="CHM_COSSENO",
    )


def _calcular_fallback_harmonico(
    pico: Pico,
    dt_alvo: datetime,
    fator_amplitude: float = 1.0,
) -> LeituraMare:
    """Fallback harmônico semidiurno M2 calibrado para referência de maré."""
    amplitude_pico = max(0.3, float(pico.amplitude_media_fallback or Decimal("2.40"))) * fator_amplitude
    semi_amplitude = amplitude_pico / 2.0
    nivel_base = 0.25 if amplitude_pico >= 2.0 else 0.65

    epoca_ref = datetime(2026, 1, 1, 0, 0, tzinfo=dt_timezone.utc)
    dt_utc = dt_alvo.astimezone(dt_timezone.utc)
    horas_desde_epoca = (dt_utc - epoca_ref).total_seconds() / 3600.0

    ciclo_lunar_rad = 2.0 * math.pi * (horas_desde_epoca / (29.53059 * 24.0))
    modulacao = 1.0 + 0.20 * math.cos(ciclo_lunar_rad)

    amplitude_modulada = semi_amplitude * modulacao
    fase_m2 = 2.0 * math.pi * (horas_desde_epoca / PERIODO_M2_HORAS)
    fator_onda = 0.5 * (1.0 + math.cos(fase_m2))
    altura_atual = nivel_base + amplitude_modulada * fator_onda

    dt_mais_15m = dt_utc + timedelta(minutes=15)
    horas_fut = (dt_mais_15m - epoca_ref).total_seconds() / 3600.0
    fase_m2_fut = 2.0 * math.pi * (horas_fut / PERIODO_M2_HORAS)
    fator_onda_fut = 0.5 * (1.0 + math.cos(fase_m2_fut))
    altura_fut = nivel_base + amplitude_modulada * fator_onda_fut

    nivel_referencia = nivel_base + (amplitude_modulada * 0.5)
    delta_15m = altura_fut - altura_atual
    if abs(delta_15m) < 0.015:
        tendencia: TendenciaMare = "CHEIA" if altura_atual >= nivel_referencia else "SECA"
    elif delta_15m > 0:
        tendencia = "ENCHENDO"
    else:
        tendencia = "VAZANDO"

    return LeituraMare(
        altura_m=_arredondar_2(altura_atual),
        tendencia=tendencia,
        fonte="HARMONICO_M2",
    )


def _registrar_aviso_fallback(pico: Pico, dt_local: datetime, motivo: str) -> None:
    dt_utc = dt_local.astimezone(dt_timezone.utc)
    bloco = f"{dt_utc:%Y-%m-%d}-{dt_utc.hour // 12}"
    chave = (int(pico.id or 0), bloco, motivo)
    if chave in _LOG_FALLBACK_VISTO:
        return
    if len(_LOG_FALLBACK_VISTO) >= _MAX_LOG_FALLBACK:
        _LOG_FALLBACK_VISTO.clear()
    _LOG_FALLBACK_VISTO.add(chave)
    logger.warning(
        "Mare em fallback HARMONICO_M2 para pico=%s (ID %s, porto_ref=%s) em %s: %s",
        pico.nome,
        pico.id,
        pico.porto_referencia_id,
        dt_local.isoformat(),
        motivo,
    )


def _obter_extremos_deslocados(
    porto_id: int,
    defasagem_minutos: int,
    dt_local: datetime,
    tz,
) -> list[tuple[datetime, float]]:
    deslocamento = timedelta(minutes=defasagem_minutos)
    dt_porto = dt_local - deslocamento
    margem = timedelta(hours=MARGEM_EXTREMOS_HORAS) + abs(deslocamento)
    janela_inicio = dt_porto - margem
    janela_fim = dt_porto + margem

    janela_inicio_utc = janela_inicio.astimezone(dt_timezone.utc).isoformat()
    janela_fim_utc = janela_fim.astimezone(dt_timezone.utc).isoformat()
    chave = (porto_id, defasagem_minutos, _resolver_timezone_chave(tz), janela_inicio_utc, janela_fim_utc)

    if chave in _CACHE_EXTREMOS:
        return _CACHE_EXTREMOS[chave]

    extremos_raw = ExtremoMare.objects.filter(
        porto_id=porto_id,
        data_hora__gte=janela_inicio,
        data_hora__lte=janela_fim,
    ).order_by("data_hora")

    extremos_por_instante: dict[datetime, float] = {}
    for ext in extremos_raw:
        ext_local = _garantir_aware(ext.data_hora, tz) + deslocamento
        extremos_por_instante[ext_local] = float(ext.altura_metros)

    ordenados = sorted(extremos_por_instante.items(), key=lambda item: item[0])
    deduplicados = _deduplicar_extremos_ordenados(ordenados)

    if len(_CACHE_EXTREMOS) >= _MAX_CACHE_EXTREMOS:
        _CACHE_EXTREMOS.clear()
    _CACHE_EXTREMOS[chave] = deduplicados
    return deduplicados


def calcular_mare_para_pico(pico: Pico, data_hora: datetime) -> LeituraMare | None:
    """
    Calcula altura e tendência da maré para um pico em `data_hora`.
    Retorna None se o pico não for do ambiente 'MAR' (lagoas são maré-free).
    """
    if getattr(pico, "ambiente", None) != "MAR":
        return None

    tz = timezone.get_current_timezone()
    dt_local = _garantir_aware(data_hora, tz)
    fator_amplitude = _fator_amplitude_pico(pico)

    if not pico.porto_referencia_id:
        _registrar_aviso_fallback(pico, dt_local, "sem porto_referencia_id")
        return _calcular_fallback_harmonico(pico, dt_local, fator_amplitude)

    extremos_ordenados = _obter_extremos_deslocados(
        porto_id=pico.porto_referencia_id,
        defasagem_minutos=int(pico.defasagem_minutos or 0),
        dt_local=dt_local,
        tz=tz,
    )

    par = _selecionar_par_alternado(extremos_ordenados, dt_local)
    if par is None:
        _registrar_aviso_fallback(
            pico,
            dt_local,
            f"sem par de extremos na janela ({len(extremos_ordenados)} encontrados)",
        )
        return _calcular_fallback_harmonico(pico, dt_local, fator_amplitude)

    (t0, h0), (t1, h1) = par
    return _interpolar_cossenoidal(dt_local, t0, h0, t1, h1, fator_amplitude)