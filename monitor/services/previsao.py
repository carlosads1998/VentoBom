from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import logging
from statistics import median
import threading
import time
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
import requests
from requests.adapters import HTTPAdapter

from monitor.models import Pico, PrevisaoHoraria, ScoreModalidadeHorario
from monitor.services.mare import calcular_mare_para_pico

logger = logging.getLogger(__name__)

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"

MODALIDADES_MAR = ("surf", "bodyboard", "kitesurf", "windsurf", "natacao", "sup")
MODALIDADES_LAGOA = ("kitesurf", "windsurf", "natacao", "sup")
MODELOS_VENTO = ("gfs_seamless",)

HOURLY_WEATHER_VARS = ",".join([
    "temperature_2m",
    "precipitation",
    "cloud_cover",
    "uv_index",
    "wind_speed_10m",
    "wind_gusts_10m",
    "wind_direction_10m",
])

HOURLY_MARINE_VARS = ",".join([
    "wave_height",
    "wave_period",
    "swell_wave_height",
    "swell_wave_period",
    "swell_wave_peak_period",
    "swell_wave_direction",
    "sea_surface_temperature",
])

INTERVALO_ENTRE_REQUISICOES_S = 0.75
REQUEST_TIMEOUT: tuple[float, float] = (10.0, 35.0)
CACHE_TTL_SEGUNDOS = 3600
FATOR_ALTURA_SURF_POR_PICO: dict[str, float] = {}

# Calibração de vento (não envolve maré); lagoas permanecem sem cálculo marinho.
FATOR_VENTO_POR_AMBIENTE: dict[str, float] = {
    "LAGOA": 1.00,
    "MAR": 1.00,
}

_THREAD_LOCAL = threading.local()


class OpenMeteoRateLimitError(RuntimeError):
    """Indica bloqueio temporário (429) no endpoint do Open-Meteo."""


def _obter_sessao() -> requests.Session:
    sessao = getattr(_THREAD_LOCAL, "session", None)
    if sessao is None:
        sessao = requests.Session()
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4)
        sessao.mount("https://", adapter)
        sessao.mount("http://", adapter)
        _THREAD_LOCAL.session = sessao
    return sessao


def _resolver_timezone_nome(tz) -> str:
    chave = getattr(tz, "key", None)
    if isinstance(chave, str) and chave.strip():
        return chave.strip()
    zone = getattr(tz, "zone", None)
    if isinstance(zone, str) and zone.strip():
        return zone.strip()
    return str(tz)


def _dec(valor: Any, casas: str = "0.1") -> Decimal | None:
    if valor is None:
        return None
    try:
        num = float(valor)
        if num != num:
            return None
        return Decimal(f"{num:.6f}").quantize(Decimal(casas), rounding=ROUND_HALF_UP)
    except Exception:
        return None


def _int_ou_none(valor: Any) -> int | None:
    if valor is None:
        return None
    try:
        num = float(valor)
        if num != num:
            return None
        return int(round(num))
    except Exception:
        return None


def _float_ou_none(valor: Any) -> float | None:
    if valor is None:
        return None
    try:
        num = float(valor)
        return num if num == num else None
    except Exception:
        return None


def _valor_em_idx(serie: dict[str, list[Any]], campo: str, idx: int) -> Any:
    valores = serie.get(campo)
    if not isinstance(valores, list) or idx >= len(valores):
        return None
    return valores[idx]


def _fator_surf_pico(pico: Pico) -> float:
    chave = (pico.nome or "").strip().lower()
    fator = FATOR_ALTURA_SURF_POR_PICO.get(chave, 1.0)
    return fator if fator > 0 else 1.0


def _mediana_ou_none(valores: list[Any]) -> float | None:
    limpos: list[float] = []
    for v in valores:
        num = _float_ou_none(v)
        if num is not None:
            limpos.append(num)
    if not limpos:
        return None
    return float(median(limpos))


def deduplicar_extremos(
    eventos: list[dict[str, Any]],
    min_horas: float = 3.0,
    modo: str = "min",
) -> list[dict[str, Any]]:
    """Remove extremos duplicados/vizinhos em platô (ex.: duas baixa-mares seguidas)."""
    if not eventos:
        return []
    ordenados = sorted(eventos, key=lambda item: item["hora"])
    resultado: list[dict[str, Any]] = []

    for evento in ordenados:
        if not resultado:
            resultado.append(evento)
            continue
        anterior = resultado[-1]
        diff_horas = abs((evento["hora"] - anterior["hora"]).total_seconds()) / 3600.0
        if diff_horas < min_horas:
            eh_melhor = (
                float(evento["valor"]) < float(anterior["valor"])
                if modo == "min"
                else float(evento["valor"]) > float(anterior["valor"])
            )
            if eh_melhor:
                resultado[-1] = evento
        else:
            resultado.append(evento)

    return resultado


def _classificar_direcao_vento(vento_vem_de_graus: int, orientacao_praia_graus: int) -> str:
    diff = abs(((vento_vem_de_graus - orientacao_praia_graus + 180) % 360) - 180)
    if diff <= 25:
        return "Maral"
    if diff <= 65:
        return "Side-Maral"
    if diff <= 115:
        return "Lateral (Side)"
    if diff <= 155:
        return "Side-Terral"
    return "Terral"


def _classificar_score(nota: int) -> str:
    if nota >= 80:
        return "EPICO"
    if nota >= 60:
        return "BOM"
    if nota >= 35:
        return "REGULAR"
    return "RUIM"


def _calcular_score_modalidade(
    modalidade: str,
    ambiente: str,
    vento_kt: float,
    rajada_kt: float,
    direcao_relativa: str,
    swell_m: float | None,
    swell_s: float | None,
    onda_total_m: float | None,
    mare_m: float | None,
    mare_tendencia: str | None,
    fator_surf: float = 1.0,
) -> tuple[int, str]:
    fator_rajada = rajada_kt / max(vento_kt, 1.0)

    if modalidade in ("kitesurf", "windsurf"):
        if vento_kt < 10.0:
            nota = max(5.0, vento_kt * 2.5)
        elif vento_kt < 15.0:
            nota = 35.0 + (vento_kt - 10.0) * 5.0
        elif vento_kt <= 25.0:
            nota = 65.0 + (vento_kt - 15.0) * 2.5
        elif vento_kt <= 32.0:
            nota = 90.0 - (vento_kt - 25.0) * 3.0
        else:
            nota = max(20.0, 69.0 - (vento_kt - 32.0) * 4.0)

        if fator_rajada > 1.35:
            nota -= min(25.0, (fator_rajada - 1.35) * 35.0)

        if ambiente == "MAR":
            if direcao_relativa == "Terral":
                nota -= 22.0
            elif direcao_relativa == "Side-Terral":
                nota -= 8.0
            elif direcao_relativa in ("Side-Maral", "Lateral (Side)"):
                nota += 8.0
            elif direcao_relativa == "Maral":
                nota += 4.0
        else:
            nota += 6.0

    elif modalidade in ("surf", "bodyboard"):
        if ambiente != "MAR":
            return 0, "RUIM"

        sem_swell_primario = swell_m is None
        base_altura = swell_m if swell_m is not None else 0.0
        altura = base_altura * fator_surf
        periodo = swell_s if swell_s is not None else 6.0

        if altura < 0.5:
            nota = 15.0 + altura * 40.0
        elif altura <= 1.8:
            nota = 35.0 + (altura - 0.5) * 27.0
        elif altura <= 2.8:
            nota = 68.0 - (altura - 1.8) * 10.0
        else:
            nota = max(20.0, 58.0 - (altura - 2.8) * 14.0)

        if sem_swell_primario:
            nota = min(nota, 25.0)
        else:
            nota += max(-8.0, min(22.0, (periodo - 6.0) * 2.8))

        if direcao_relativa == "Terral":
            nota += 14.0 if vento_kt <= 14 else 6.0
        elif direcao_relativa == "Side-Terral":
            nota += 9.0 if vento_kt <= 14 else 2.0
        elif direcao_relativa == "Lateral (Side)":
            nota -= vento_kt * 0.35
        else:
            nota -= vento_kt * 0.85

        if mare_tendencia == "ENCHENDO":
            nota += 5.0
        elif mare_tendencia == "CHEIA":
            nota += 2.0
        elif mare_tendencia == "SECA":
            nota -= 4.0

    else:
        agitacao = onda_total_m if onda_total_m is not None else (vento_kt * 0.03)
        nota = 88.0 - (vento_kt * 1.4) - (agitacao * 14.0)
        if fator_rajada > 1.5:
            nota -= min(15.0, (fator_rajada - 1.5) * 12.0)
        if ambiente == "LAGOA":
            nota += 8.0

    nota_final = max(0, min(100, int(round(nota))))
    return nota_final, _classificar_score(nota_final)


def _montar_chave_cache(url: str, params: dict[str, Any]) -> str:
    lat = round(float(params.get("latitude", 0.0)), 2)
    lon = round(float(params.get("longitude", 0.0)), 2)
    dias = params.get("forecast_days", 3)
    modelos = str(params.get("models", "default")).replace(",", "-")
    unidade = str(params.get("wind_speed_unit", "default"))
    tz_nome = str(params.get("timezone", "utc")).replace("/", "_")
    janela = timezone.localtime(timezone.now()).strftime("%Y%m%d%H")
    tipo = "marine" if "marine" in url else "weather"
    return f"openmeteo:{tipo}:{lat}:{lon}:d{dias}:m{modelos}:u{unidade}:tz{tz_nome}:{janela}"


def _buscar_json_com_retry(
    url: str,
    params: dict[str, Any],
    tentativas: int = 2,
    usar_cache: bool = True,
) -> dict[str, Any]:
    chave_cache = _montar_chave_cache(url, params) if usar_cache else ""
    if chave_cache:
        try:
            cached = cache.get(chave_cache)
            if isinstance(cached, dict) and cached.get("hourly"):
                return cached
        except Exception:
            pass

    ultimo_erro: Exception | None = None
    sessao = _obter_sessao()
    max_tentativas = max(1, tentativas)

    for tentativa in range(1, max_tentativas + 1):
        try:
            if INTERVALO_ENTRE_REQUISICOES_S > 0:
                time.sleep(INTERVALO_ENTRE_REQUISICOES_S)
            resp = sessao.get(url, params=params, timeout=REQUEST_TIMEOUT)
            if resp.status_code == 429:
                raise OpenMeteoRateLimitError(
                    f"429 Client Error: Too Many Requests for url: {resp.url}"
                )
            resp.raise_for_status()
            payload = resp.json()
            if chave_cache and isinstance(payload, dict) and payload.get("hourly"):
                try:
                    cache.set(chave_cache, payload, timeout=CACHE_TTL_SEGUNDOS)
                except Exception:
                    pass
            return payload
        except OpenMeteoRateLimitError:
            raise
        except Exception as exc:
            ultimo_erro = exc
            if tentativa < max_tentativas:
                time.sleep(min(2.0 * tentativa, 6.0))

    raise RuntimeError(f"Falha ao consultar {url}: {ultimo_erro}")


def _extrair_serie_modelo(w_hourly: dict[str, list[Any]], campo: str, modelo: str, idx: int) -> Any:
    chave_modelo = f"{campo}_{modelo}"
    if chave_modelo in w_hourly and idx < len(w_hourly[chave_modelo]):
        return w_hourly[chave_modelo][idx]
    if campo in w_hourly and idx < len(w_hourly[campo]):
        return w_hourly[campo][idx]
    return None


def atualizar_previsao_pico(pico: Pico, dias: int = 3, usar_cache: bool = True) -> int:
    tz = timezone.get_current_timezone()
    tz_nome = _resolver_timezone_nome(tz)
    eh_mar = pico.ambiente == "MAR"

    weather_params = {
        "latitude": float(pico.latitude),
        "longitude": float(pico.longitude),
        "hourly": HOURLY_WEATHER_VARS,
        "models": ",".join(MODELOS_VENTO),
        "wind_speed_unit": "kn",
        "timezone": tz_nome,
        "forecast_days": dias,
    }
    weather_data = _buscar_json_com_retry(WEATHER_URL, weather_params, usar_cache=usar_cache)
    w_hourly = weather_data.get("hourly", {})
    tempos = w_hourly.get("time", [])

    m_hourly: dict[str, list[Any]] = {}
    if eh_mar:
        marine_params = {
            "latitude": float(pico.latitude),
            "longitude": float(pico.longitude),
            "hourly": HOURLY_MARINE_VARS,
            "timezone": tz_nome,
            "forecast_days": dias,
        }
        marine_data = _buscar_json_com_retry(MARINE_URL, marine_params, usar_cache=usar_cache)
        m_hourly = marine_data.get("hourly", {})

    if not tempos:
        return 0

    modalidades_ativas = MODALIDADES_MAR if eh_mar else MODALIDADES_LAGOA
    fator_surf = _fator_surf_pico(pico)
    fator_vento = FATOR_VENTO_POR_AMBIENTE.get(pico.ambiente, 1.0)
    fontes_mare_vistas: set[str] = set()
    rajadas_ausentes = 0

    horarios_locais: list[datetime] = []
    previsoes_objs: list[PrevisaoHoraria] = []
    scores_pendentes: list[tuple[datetime, str, int, str]] = []

    for idx, iso_hora in enumerate(tempos):
        dt_naive = datetime.fromisoformat(iso_hora)
        dt_local = (
            timezone.make_aware(dt_naive, tz)
            if timezone.is_naive(dt_naive)
            else dt_naive.astimezone(tz)
        )
        horarios_locais.append(dt_local)

        vento_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "wind_speed_10m", m, idx) for m in MODELOS_VENTO]
        )
        rajada_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "wind_gusts_10m", m, idx) for m in MODELOS_VENTO]
        )
        if rajada_med is None:
            rajadas_ausentes += 1

        if vento_med is not None:
            vento_med *= fator_vento
        if rajada_med is not None:
            rajada_med *= fator_vento

        dir_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "wind_direction_10m", m, idx) for m in MODELOS_VENTO]
        )
        temp_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "temperature_2m", m, idx) for m in MODELOS_VENTO]
        )
        chuva_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "precipitation", m, idx) for m in MODELOS_VENTO]
        )
        nuvens_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "cloud_cover", m, idx) for m in MODELOS_VENTO]
        )
        uv_med = _mediana_ou_none(
            [_extrair_serie_modelo(w_hourly, "uv_index", m, idx) for m in MODELOS_VENTO]
        )

        vento_dec = _dec(vento_med if vento_med is not None else 0.0, "0.1") or Decimal("0.0")
        vento_kt = float(vento_dec)
        rajada_raw = rajada_med if rajada_med is not None else vento_kt
        rajada_dec = _dec(max(vento_kt, rajada_raw), "0.1") or vento_dec
        rajada_kt = float(rajada_dec)
        vento_dir = _int_ou_none(dir_med) or 0
        dir_relativa = _classificar_direcao_vento(vento_dir, pico.orientacao_graus)

        if eh_mar:
            mare = calcular_mare_para_pico(pico, dt_local)
            mare_altura = mare.altura_m if mare else None
            mare_tend = mare.tendencia if mare else None
            if mare and mare.fonte:
                fontes_mare_vistas.add(mare.fonte)

            swell_m_dec = _dec(_valor_em_idx(m_hourly, "swell_wave_height", idx), "0.01")
            swell_periodo_raw = _valor_em_idx(m_hourly, "swell_wave_peak_period", idx)
            if swell_periodo_raw is None:
                swell_periodo_raw = _valor_em_idx(m_hourly, "swell_wave_period", idx)
            swell_s_dec = _dec(swell_periodo_raw, "0.1")
            swell_dir_val = _int_ou_none(_valor_em_idx(m_hourly, "swell_wave_direction", idx))
            onda_m_dec = _dec(_valor_em_idx(m_hourly, "wave_height", idx), "0.01")
            onda_s_dec = _dec(_valor_em_idx(m_hourly, "wave_period", idx), "0.1")
            temp_agua_dec = _dec(_valor_em_idx(m_hourly, "sea_surface_temperature", idx), "0.1")
        else:
            mare_altura = None
            mare_tend = None
            swell_m_dec = None
            swell_s_dec = None
            swell_dir_val = None
            onda_m_dec = None
            onda_s_dec = None
            temp_agua_dec = None

        previsoes_objs.append(
            PrevisaoHoraria(
                pico=pico,
                data_hora=dt_local,
                temperatura_ar=_dec(temp_med, "0.1"),
                vento_velocidade_knots=vento_dec,
                vento_rajada_knots=rajada_dec,
                vento_direcao_graus=vento_dir,
                direcao_vento_relativa=dir_relativa,
                precipitacao_mm=_dec(chuva_med if chuva_med is not None else 0.0, "0.01") or Decimal("0.00"),
                cobertura_nuvens_pct=_int_ou_none(nuvens_med) or 0,
                indice_uv=_dec(uv_med if uv_med is not None else 0.0, "0.1") or Decimal("0.0"),
                swell_altura_m=swell_m_dec,
                swell_periodo_s=swell_s_dec,
                swell_direcao_graus=swell_dir_val,
                onda_total_altura_m=onda_m_dec,
                onda_total_periodo_s=onda_s_dec,
                temperatura_agua=temp_agua_dec,
                mare_altura_m=mare_altura,
                mare_tendencia=mare_tend,
            )
        )

        swell_float = float(swell_m_dec) if swell_m_dec is not None else None
        swell_s_float = float(swell_s_dec) if swell_s_dec is not None else None
        onda_float = float(onda_m_dec) if onda_m_dec is not None else None
        mare_float = float(mare_altura) if (eh_mar and mare_altura is not None) else None
        mare_tend_score = mare_tend if eh_mar else None

        for mod in modalidades_ativas:
            score_num, classe = _calcular_score_modalidade(
                modalidade=mod,
                ambiente=pico.ambiente,
                vento_kt=vento_kt,
                rajada_kt=rajada_kt,
                direcao_relativa=dir_relativa,
                swell_m=swell_float,
                swell_s=swell_s_float,
                onda_total_m=onda_float,
                mare_m=mare_float,
                mare_tendencia=mare_tend_score,
                fator_surf=fator_surf,
            )
            scores_pendentes.append((dt_local, mod, score_num, classe))

    campos_previsao = [
        "temperatura_ar",
        "vento_velocidade_knots",
        "vento_rajada_knots",
        "vento_direcao_graus",
        "direcao_vento_relativa",
        "precipitacao_mm",
        "cobertura_nuvens_pct",
        "indice_uv",
        "swell_altura_m",
        "swell_periodo_s",
        "swell_direcao_graus",
        "onda_total_altura_m",
        "onda_total_periodo_s",
        "temperatura_agua",
        "mare_altura_m",
        "mare_tendencia",
    ]

    with transaction.atomic():
        PrevisaoHoraria.objects.bulk_create(
            previsoes_objs,
            update_conflicts=True,
            unique_fields=["pico", "data_hora"],
            update_fields=campos_previsao,
        )

        previsoes_map = {
            p.data_hora: p.id
            for p in PrevisaoHoraria.objects.filter(
                pico=pico,
                data_hora__in=horarios_locais,
            ).only("id", "data_hora")
        }

        prev_ids = list(previsoes_map.values())
        if prev_ids:
            ScoreModalidadeHorario.objects.filter(previsao_id__in=prev_ids).exclude(
                modalidade__in=modalidades_ativas
            ).delete()

        scores_objs: list[ScoreModalidadeHorario] = []
        for dt_local, mod, score_num, classe in scores_pendentes:
            prev_id = previsoes_map.get(dt_local)
            if prev_id is None:
                continue
            scores_objs.append(
                ScoreModalidadeHorario(
                    previsao_id=prev_id,
                    modalidade=mod,
                    score_numerico=score_num,
                    classificacao=classe,
                )
            )

        if scores_objs:
            ScoreModalidadeHorario.objects.bulk_create(
                scores_objs,
                update_conflicts=True,
                unique_fields=["previsao", "modalidade"],
                update_fields=["score_numerico", "classificacao"],
            )

    if rajadas_ausentes:
        logger.warning(
            "Rajadas ausentes em %d/%d horas para %s (ID %s) com modelos=%s",
            rajadas_ausentes,
            len(tempos),
            pico.nome,
            pico.pk,
            ",".join(MODELOS_VENTO),
        )

    if eh_mar and fontes_mare_vistas:
        logger.info(
            "Mare atualizada para %s (ID %s) usando fontes: %s",
            pico.nome,
            pico.pk,
            ", ".join(sorted(fontes_mare_vistas)),
        )

    return len(previsoes_objs)