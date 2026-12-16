from __future__ import annotations

from django.utils import timezone

from monitor.models import Pico, PrevisaoHoraria, ScoreModalidadeHorario
from monitor.services.previsao import MODALIDADES_LAGOA, MODALIDADES_MAR

PRIORIDADE_POR_MODALIDADE: dict[str, list[str]] = {
    "surf": ["swell", "mare", "vento", "onda_total", "avaliacao", "clima"],
    "bodyboard": ["swell", "mare", "vento", "onda_total", "avaliacao", "clima"],
    "kitesurf": ["vento", "chop_lagoa", "onda_total", "mare", "avaliacao", "clima"],
    "windsurf": ["vento", "chop_lagoa", "onda_total", "mare", "avaliacao", "clima"],
    "natacao": ["chop_lagoa", "onda_total", "vento", "mare", "avaliacao", "clima"],
    "sup": ["chop_lagoa", "onda_total", "vento", "mare", "avaliacao", "clima"],
}

MODALIDADES_FOCO_SWELL = {"surf", "bodyboard"}
MAX_HORAS_CONSULTA = 168


def _to_float(valor) -> float | None:
    if valor is None:
        return None
    try:
        num = float(valor)
    except (TypeError, ValueError):
        return None
    return num if num == num else None


def calcular_potencia_onda_kwm(altura_m: float | None, periodo_s: float | None) -> float | None:
    if altura_m is None or periodo_s is None:
        return None
    if altura_m <= 0 or periodo_s <= 0:
        return None
    return round(0.49 * (altura_m ** 2) * periodo_s, 2)


def modalidades_disponiveis_para_pico(pico: Pico) -> list[str]:
    if pico.ambiente == "LAGOA":
        return list(MODALIDADES_LAGOA)
    return list(MODALIDADES_MAR)


def obter_pacote_previsao(pico: Pico, modalidade: str | None = None) -> dict:
    disponiveis = modalidades_disponiveis_para_pico(pico)
    mod_ativa = modalidade if modalidade in disponiveis else disponiveis[0]
    foco_swell = pico.ambiente == "MAR" and mod_ativa in MODALIDADES_FOCO_SWELL

    agora = timezone.localtime(timezone.now())
    inicio_janela = agora.replace(minute=0, second=0, microsecond=0)

    previsoes_qs = (
        PrevisaoHoraria.objects.filter(pico=pico, data_hora__gte=inicio_janela)
        .prefetch_related("scores")
        .order_by("data_hora")[:MAX_HORAS_CONSULTA]
    )

    horarios = []
    for prev in previsoes_qs:
        score_obj = next((s for s in prev.scores.all() if s.modalidade == mod_ativa), None)

        swell_m = _to_float(prev.swell_altura_m)
        swell_s = _to_float(prev.swell_periodo_s)
        onda_total_m = _to_float(prev.onda_total_altura_m)
        onda_total_s = _to_float(prev.onda_total_periodo_s)

        potencia_swell_kwm = calcular_potencia_onda_kwm(swell_m, swell_s)
        potencia_onda_total_kwm = calcular_potencia_onda_kwm(onda_total_m, onda_total_s)

        if foco_swell:
            altura_principal_m = swell_m if swell_m is not None else onda_total_m
            periodo_principal_s = swell_s if swell_s is not None else onda_total_s
            potencia_principal_kwm = (
                potencia_swell_kwm
                if potencia_swell_kwm is not None
                else calcular_potencia_onda_kwm(altura_principal_m, periodo_principal_s)
            )
            fonte_ondulacao = "swell" if swell_m is not None else "onda_total_fallback"
        else:
            altura_principal_m = onda_total_m if onda_total_m is not None else swell_m
            periodo_principal_s = onda_total_s if onda_total_s is not None else swell_s
            potencia_principal_kwm = (
                potencia_onda_total_kwm
                if potencia_onda_total_kwm is not None
                else calcular_potencia_onda_kwm(altura_principal_m, periodo_principal_s)
            )
            fonte_ondulacao = "onda_total"

        horarios.append(
            {
                "data_hora": timezone.localtime(prev.data_hora),
                "vento_kt": _to_float(prev.vento_velocidade_knots),
                "rajada_kt": _to_float(prev.vento_rajada_knots),
                "vento_dir_graus": prev.vento_direcao_graus,
                "vento_relativa": prev.direcao_vento_relativa,
                "temp_ar": _to_float(prev.temperatura_ar),
                "chuva_mm": _to_float(prev.precipitacao_mm),
                "nuvens_pct": prev.cobertura_nuvens_pct,
                "uv": _to_float(prev.indice_uv),
                "swell_m": swell_m,
                "swell_s": swell_s,
                "swell_dir_graus": prev.swell_direcao_graus,
                "potencia_swell_kwm": potencia_swell_kwm,
                "onda_total_m": onda_total_m,
                "onda_total_s": onda_total_s,
                "potencia_onda_total_kwm": potencia_onda_total_kwm,
                "ondulacao_principal_m": altura_principal_m,
                "ondulacao_principal_s": periodo_principal_s,
                "potencia_principal_kwm": potencia_principal_kwm,
                "fonte_ondulacao": fonte_ondulacao,
                "temp_agua": _to_float(prev.temperatura_agua),
                "mare_m": _to_float(prev.mare_altura_m),
                "mare_tendencia": prev.mare_tendencia,
                "score": score_obj.score_numerico if score_obj else None,
                "classificacao": score_obj.classificacao if score_obj else None,
            }
        )

    atual = horarios[0] if horarios else None
    ordem_blocos = PRIORIDADE_POR_MODALIDADE.get(mod_ativa, ["vento", "avaliacao", "clima"])
    if pico.ambiente == "LAGOA":
        ordem_blocos = [b for b in ordem_blocos if b not in ("swell", "mare", "onda_total")]
    else:
        ordem_blocos = [b for b in ordem_blocos if b != "chop_lagoa"]

    return {
        "pico": pico,
        "ambiente": pico.ambiente,
        "modalidade_ativa": mod_ativa,
        "foco_swell": foco_swell,
        "modalidades_disponiveis": [
            (code, dict(ScoreModalidadeHorario.MODALIDADE_CHOICES)[code]) for code in disponiveis
        ],
        "resumo_avaliacao": pico.resumo_avaliacao(),
        "ordem_blocos": ordem_blocos,
        "atual": atual,
        "horarios": horarios,
    }