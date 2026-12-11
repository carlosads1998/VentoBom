import os
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

MARINE_URL = os.getenv("OPEN_METEO_MARINE_URL", "https://marine-api.open-meteo.com/v1/marine")
WEATHER_URL = os.getenv("OPEN_METEO_WEATHER_URL", "https://api.open-meteo.com/v1/forecast")
TZ_LOCAL = ZoneInfo("America/Fortaleza")


def _indice_mais_proximo(lista_horarios: list[str], alvo: str) -> int | None:
    try:
        return lista_horarios.index(alvo)
    except ValueError:
        return None


def _calcular_divergencia_pct(val_a: float | None, val_b: float | None) -> float:
    if val_a is None or val_b is None:
        return 0.0
    media = (val_a + val_b) / 2.0
    if media == 0:
        return 0.0
    return round(abs(val_a - val_b) / media * 100.0, 1)


def buscar_previsao_pico(latitude: float, longitude: float, dias: int = 3) -> list[dict[str, Any]]:
    """
    Consulta Open-Meteo Marine e Weather (GFS + ECMWF) e retorna uma lista
    de dicionarios prontos para salvar em PrevisaoHoraria.
    """
    params_marine = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "swell_wave_height,swell_wave_period,swell_wave_direction",
        "timezone": "America/Fortaleza",
        "forecast_days": dias,
    }

    params_weather = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "wind_speed_10m,wind_gusts_10m,wind_direction_10m,uv_index,cloud_cover",
        "wind_speed_unit": "kn",
        "models": "gfs_seamless,ecmwf_ifs025",
        "timezone": "America/Fortaleza",
        "forecast_days": dias,
    }

    with httpx.Client(timeout=20.0) as client:
        resp_marine = client.get(MARINE_URL, params=params_marine)
        resp_marine.raise_for_status()
        dados_marine = resp_marine.json().get("hourly", {})

        resp_weather = client.get(WEATHER_URL, params=params_weather)
        resp_weather.raise_for_status()
        dados_weather = resp_weather.json().get("hourly", {})

    horarios = dados_weather.get("time", [])
    horarios_marine = dados_marine.get("time", [])

    # Chaves por modelo no retorno do Open-Meteo Weather
    vento_gfs = dados_weather.get("wind_speed_10m_gfs_seamless", [])
    vento_ecmwf = dados_weather.get("wind_speed_10m_ecmwf_ifs025", [])
    rajada_gfs = dados_weather.get("wind_gusts_10m_gfs_seamless", [])
    rajada_ecmwf = dados_weather.get("wind_gusts_10m_ecmwf_ifs025", [])
    dir_vento_gfs = dados_weather.get("wind_direction_10m_gfs_seamless", [])
    dir_vento_ecmwf = dados_weather.get("wind_direction_10m_ecmwf_ifs025", [])
    uv_gfs = dados_weather.get("uv_index_gfs_seamless", [])
    uv_ecmwf = dados_weather.get("uv_index_ecmwf_ifs025", [])
    nuvens_gfs = dados_weather.get("cloud_cover_gfs_seamless", [])
    nuvens_ecmwf = dados_weather.get("cloud_cover_ecmwf_ifs025", [])

    swell_alt = dados_marine.get("swell_wave_height", [])
    swell_per = dados_marine.get("swell_wave_period", [])
    swell_dir = dados_marine.get("swell_wave_direction", [])

    registros: list[dict[str, Any]] = []

    for i, iso_str in enumerate(horarios):
        dt_naive = datetime.fromisoformat(iso_str)
        dt_aware = dt_naive.replace(tzinfo=TZ_LOCAL)

        v_gfs = vento_gfs[i] if i < len(vento_gfs) else None
        v_ecm = vento_ecmwf[i] if i < len(vento_ecmwf) else None
        valores_vento = [v for v in (v_gfs, v_ecm) if v is not None]
        vento_medio = round(sum(valores_vento) / len(valores_vento), 1) if valores_vento else None

        r_gfs = rajada_gfs[i] if i < len(rajada_gfs) else None
        r_ecm = rajada_ecmwf[i] if i < len(rajada_ecmwf) else None
        valores_rajada = [r for r in (r_gfs, r_ecm) if r is not None]
        rajada_max = round(max(valores_rajada), 1) if valores_rajada else None

        dir_v = (
            dir_vento_ecmwf[i]
            if i < len(dir_vento_ecmwf) and dir_vento_ecmwf[i] is not None
            else (dir_vento_gfs[i] if i < len(dir_vento_gfs) else None)
        )

        uv_val = (
            uv_ecmwf[i]
            if i < len(uv_ecmwf) and uv_ecmwf[i] is not None
            else (uv_gfs[i] if i < len(uv_gfs) else None)
        )

        nuvens_val = (
            nuvens_ecmwf[i]
            if i < len(nuvens_ecmwf) and nuvens_ecmwf[i] is not None
            else (nuvens_gfs[i] if i < len(nuvens_gfs) else None)
        )

        idx_m = _indice_mais_proximo(horarios_marine, iso_str)

        registros.append(
            {
                "data_hora": dt_aware,
                "swell_altura_m": swell_alt[idx_m] if idx_m is not None else None,
                "swell_periodo_s": swell_per[idx_m] if idx_m is not None else None,
                "swell_direcao_graus": swell_dir[idx_m] if idx_m is not None else None,
                "vento_velocidade_nos": vento_medio,
                "vento_rajada_nos": rajada_max,
                "vento_direcao_graus": dir_v,
                "indice_uv": uv_val,
                "cobertura_nuvens_pct": nuvens_val,
                "divergencia_modelos_pct": _calcular_divergencia_pct(v_gfs, v_ecm),
            }
        )

    return registros