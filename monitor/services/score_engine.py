from dataclasses import dataclass


@dataclass
class ResultadoScore:
    score: int
    classificacao: str
    motivo: str


def _diferenca_angular(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    diff = abs((a - b) % 360.0)
    return min(diff, 360.0 - diff)


def _score_vento_surf(vento_nos: float | None, dir_vento: float | None, dir_terral: int, tol_terral: int) -> tuple[float, str]:
    if vento_nos is None:
        return 40.0, "vento sem dado"

    desvio = _diferenca_angular(dir_vento, float(dir_terral))
    if desvio is None:
        nota_dir = 60.0
        rotulo_dir = "direcao indefinida"
    elif desvio <= tol_terral:
        nota_dir = 100.0
        rotulo_dir = "terral"
    elif desvio <= tol_terral + 45:
        nota_dir = 65.0
        rotulo_dir = "cruzado"
    else:
        nota_dir = 20.0
        rotulo_dir = "maral"

    if vento_nos <= 10.0:
        nota_vel = 100.0
    elif vento_nos <= 16.0:
        nota_vel = 75.0
    elif vento_nos <= 22.0:
        nota_vel = 45.0
    else:
        nota_vel = 20.0

    nota = (nota_dir * 0.65) + (nota_vel * 0.35)
    return round(nota, 1), f"{rotulo_dir} {vento_nos:.0f}kt"


def _score_vento_kite(vento_nos: float | None, rajada_nos: float | None, v_min: float, v_max: float) -> tuple[float, str]:
    if vento_nos is None:
        return 0.0, "vento sem dado"

    if v_min <= vento_nos <= v_max:
        nota_vel = 100.0
    elif vento_nos < v_min:
        nota_vel = max(0.0, (vento_nos / max(v_min, 1.0)) * 80.0)
    else:
        excesso = vento_nos - v_max
        nota_vel = max(0.0, 100.0 - (excesso * 6.0))

    # Penaliza rajada muito acima da velocidade media
    penalidade_rajada = 0.0
    if rajada_nos is not None and vento_nos > 0:
        fator_rajada = (rajada_nos - vento_nos) / vento_nos
        if fator_rajada > 0.35:
            penalidade_rajada = min(25.0, (fator_rajada - 0.35) * 60.0)

    nota = max(0.0, nota_vel - penalidade_rajada)
    return round(nota, 1), f"vento {vento_nos:.0f}kt (raj {rajada_nos:.0f}kt)" if rajada_nos else f"vento {vento_nos:.0f}kt"


def _score_swell_surf(
    altura_m: float | None,
    periodo_s: float | None,
    dir_swell: float | None,
    dir_ideal: int,
    s_min: float,
    s_max: float,
) -> tuple[float, str]:
    if altura_m is None or altura_m < s_min:
        return 0.0, f"swell fraco ({altura_m or 0:.2f}m)"

    if altura_m <= s_max:
        nota_alt = 100.0
    else:
        nota_alt = max(40.0, 100.0 - ((altura_m - s_max) * 25.0))

    periodo = periodo_s or 8.0
    nota_per = min(100.0, max(20.0, ((periodo - 5.0) / 10.0) * 100.0))

    desvio = _diferenca_angular(dir_swell, float(dir_ideal))
    if desvio is None:
        nota_dir = 70.0
    elif desvio <= 30:
        nota_dir = 100.0
    elif desvio <= 60:
        nota_dir = 75.0
    else:
        nota_dir = 45.0

    nota = (nota_alt * 0.45) + (nota_per * 0.30) + (nota_dir * 0.25)
    return round(nota, 1), f"swell {altura_m:.2f}m@{periodo:.0f}s"


def _score_uv(uv: float | None) -> float:
    if uv is None:
        return 80.0
    if uv <= 7.0:
        return 100.0
    if uv <= 10.0:
        return 75.0
    return 40.0


def calcular_score_hora(pico, dados_hora: dict, modalidade_alvo: str | None = None) -> ResultadoScore:
    """
    Calcula o score de 0 a 100 para um registro horario e um objeto Pico.
    """
    modalidade = modalidade_alvo or pico.modalidade
    hora = dados_hora["data_hora"].hour

    # Filtro impeditivo: janela diurna basica (05h as 18h)
    if hora < 5 or hora > 18:
        return ResultadoScore(score=0, classificacao="Fora da janela", motivo="fora do horario diurno")

    swell_alt = dados_hora.get("swell_altura_m")
    swell_per = dados_hora.get("swell_periodo_s")
    swell_dir = dados_hora.get("swell_direcao_graus")
    vento_vel = dados_hora.get("vento_velocidade_nos")
    vento_raj = dados_hora.get("vento_rajada_nos")
    vento_dir = dados_hora.get("vento_direcao_graus")
    uv = dados_hora.get("indice_uv")
    divergencia = dados_hora.get("divergencia_modelos_pct", 0.0) or 0.0

    # Filtro impeditivo de rajada extrema
    if vento_raj is not None and vento_raj > 34.0:
        return ResultadoScore(score=0, classificacao="Risco", motivo=f"rajada extrema ({vento_raj:.0f}kt)")

    nota_uv = _score_uv(uv)

    if modalidade == "kite":
        if vento_vel is None or vento_vel < pico.vento_min_nos:
            return ResultadoScore(score=0, classificacao="Sem vento", motivo=f"vento {vento_vel or 0:.0f}kt abaixo do minimo")
        nota_vento, desc_vento = _score_vento_kite(vento_vel, vento_raj, pico.vento_min_nos, pico.vento_max_nos)
        nota_swell, desc_swell = _score_swell_surf(
            swell_alt, swell_per, swell_dir, pico.direcao_swell_ideal_graus, pico.swell_min_m, pico.swell_max_m
        )
        # Pesos Kite (sem mare calculada ainda: vento 65%, swell/condicao 20%, UV 15%)
        score_bruto = (nota_vento * 0.65) + (nota_swell * 0.20) + (nota_uv * 0.15)
        motivo = f"{desc_vento} | {desc_swell} | UV {uv or 0:.1f}"
    else:
        # Surf ou ambos (foco em onda + vento)
        if swell_alt is None or swell_alt < pico.swell_min_m:
            return ResultadoScore(score=0, classificacao="Flat / Fraco", motivo=f"swell {swell_alt or 0:.2f}m abaixo do minimo")
        nota_swell, desc_swell = _score_swell_surf(
            swell_alt, swell_per, swell_dir, pico.direcao_swell_ideal_graus, pico.swell_min_m, pico.swell_max_m
        )
        nota_vento, desc_vento = _score_vento_surf(
            vento_vel, vento_dir, pico.direcao_terral_graus, pico.tolerancia_terral_graus
        )
        # Pesos Surf (sem mare calculada ainda: swell 50%, vento 40%, UV 10%)
        score_bruto = (nota_swell * 0.50) + (nota_vento * 0.40) + (nota_uv * 0.10)
        motivo = f"{desc_swell} | {desc_vento} | UV {uv or 0:.1f}"

    if divergencia > 20.0:
        score_bruto *= 0.90
        motivo += f" | divergencia modelos {divergencia:.0f}%"

    score_final = max(0, min(100, round(score_bruto)))

    if score_final >= 80:
        classificacao = "Classico / Top"
    elif score_final >= 65:
        classificacao = "Bom"
    elif score_final >= 45:
        classificacao = "Regular"
    else:
        classificacao = "Fraco"

    return ResultadoScore(score=score_final, classificacao=classificacao, motivo=motivo)