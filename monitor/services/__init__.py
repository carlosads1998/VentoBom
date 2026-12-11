def graus_para_bussola(graus) -> str:
    if graus is None:
        return "--"
    direcoes = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return direcoes[round(int(graus) / 22.5) % 16]

def traduzir_altura_corpo(altura_m: float) -> str:
    if altura_m < 0.45:
        return "Mar liso / marolinha na canela"
    elif altura_m < 0.85:
        return "Altura até a cintura • calmas"
    elif altura_m < 1.35:
        return "Altura até o peito • constantes"
    elif altura_m < 1.90:
        return "Altura da cabeça • séries firmes"
    return "Acima da cabeça • mar pesado"

def classificar_vento_humano(angulo_costa: int, direcao_vento: int) -> tuple[str, str]:
    if direcao_vento is None:
        return ("Neutro", "Variável na costa")
    diff = abs((direcao_vento - angulo_costa + 180) % 360 - 180)
    if diff >= 150:
        return ("Offshore puro", "Da terra para o mar (cuidado para não afastar)")
    elif diff >= 115:
        return ("Side-offshore", "Diagonal para fora (exige atenção para voltar)")
    elif diff >= 65:
        return ("Side-shore", "De lado (Lateral, mais seguro)")
    elif diff >= 30:
        return ("Side-onshore", "Entrando de lado (mais seguro para voltar à areia)")
    return ("Onshore puro", "Direto para a praia (deixa o mar mais mexido)")

def traduzir_forca_onda(potencia_kw: float) -> str:
    if potencia_kw >= 12.0:
        return "Onda forte / pesada (exige mais preparo)"
    elif potencia_kw >= 4.0:
        return "Força moderada (bom para manobrar)"
    return "Onda leve / tranquila"

def traduzir_periodo_onda(periodo_s: int) -> str:
    if periodo_s >= 12:
        return f"Séries longas e bem formadas ({periodo_s}s)"
    elif periodo_s >= 9:
        return f"Ondas médias e espaçadas ({periodo_s}s)"
    return f"Ondas curtas e mexidas ({periodo_s}s)"

def recomendar_equipamento_detalhado(esporte: str, vento_nos: float, altura: float) -> str:
    if esporte == "kite":
        if vento_nos < 10:
            return "Vento fraco: pipa grande (15m²–17m²) ou prancha Hydrofoil para aproveitar a brisa."
        elif vento_nos <= 14:
            return "Pipa de 13m² encaixa bem; se o vento subir nas rajadas, tenha uma 12m² engatilhada."
        elif vento_nos <= 18:
            return "Pipa de 12m² garante bom planeio; se apertar nas rajadas, uma 10m² dá mais controle."
        elif vento_nos <= 23:
            return "Pipa de 10m² ideal para manobras; se velejar de prancha Wave, reduza 1m²."
        elif vento_nos <= 28:
            return "Vento forte: pipa de 8m² ou 7m² para velejar com margem de segurança."
        return "Vento extremo: apenas pipas pequenas (5m²–6m²) para velejadores experientes."
    elif esporte == "surf":
        if altura < 0.7:
            return "Mar pequeno: prancha com maior volume (Funboard, Longboard ou Fish) facilita entrar nas ondas."
        elif altura <= 1.4:
            return "Pranchinha All-Round ou Fish para ganhar velocidade nas seções; evite bancadas muito rasas."
        return "Séries pesadas: pranchinha com mais borda ou Step-Up para segurança nas descidas."
    elif esporte == "natacao":
        return "Boia de sinalização obrigatória e touca visível; prefira nadar paralelo à linha da arrebentação."
    return "Prancha de remada All-Round com leash preso; evite se afastar da margem se o vento subir."

def calcular_score(previsao, esporte: str, angulo_costa: int, nivel: str = "intermediario", peso_kg: int = 75, is_lagoa: bool = False) -> dict:
    altura = float(previsao.onda_altura_m or 0)
    periodo = int(previsao.onda_periodo_s or 0)
    vento_kmh = float(previsao.vento_velocidade_kmh or 0)
    rajada_kmh = float(previsao.vento_rajada_kmh or 0)
    mare = float(previsao.mare_altura_m or 1.0)
    potencia_kw = round(0.49 * (altura ** 2) * periodo, 1)

    vento_nos = vento_kmh / 1.852
    rajada_nos = rajada_kmh / 1.852
    delta_rajada_nos = max(0.0, rajada_nos - vento_nos)

    termo_tecnico, vento_frase = classificar_vento_humano(angulo_costa, previsao.vento_direcao_graus)
    altura_corpo = "Água lisa (Lagoa / Flatwater)" if is_lagoa else traduzir_altura_corpo(altura)
    forca_onda_frase = "Sem ondulação (Flatwater)" if is_lagoa else traduzir_forca_onda(potencia_kw)
    periodo_frase = "Espelho d'água liso" if is_lagoa else traduzir_periodo_onda(periodo)

    positivos, negativos = [], []
    kill_switch_ativo = False
    score_teto = 10.0
    alerta_hero = "Sem alertas críticos • Respeite a sinalização local"

    if esporte == "surf" and is_lagoa:
        return {
            "score": 1.0,
            "selo_hero": "LAGOA SEM ONDAS",
            "rotulo_curto": "Sem onda",
            "badge_hex": "#7F8C8D",
            "traducao_1_linha": "Este pico é uma lagoa de água lisa para Kitesurf e SUP; não possui ondulação para Surf.",
            "equipamento_curto": "Para Surf, selecione uma praia de mar aberto no ranking ao lado.",
            "alerta_hero": "Pico exclusivo de água lisa (Flatwater) • Sem ondas",
            "altura_corpo": "Água lisa (sem ondas)",
            "vento_frase": vento_frase,
            "vento_simples": f"Vento de {vento_nos:.0f} nós",
            "forca_onda_frase": "Sem ondulação",
            "periodo_frase": "Água parada",
            "positivos": [],
            "negativos": ["Lagoa fechada sem ondas"],
        }

    if esporte == "kite":
        n_vento = 9.5 if 14 <= vento_nos <= 26 else (6.5 if 11 <= vento_nos < 14 or 26 < vento_nos <= 30 else 2.5)
        n_rajada = 10.0 if delta_rajada_nos <= 5 else (6.0 if delta_rajada_nos <= 12 else 2.0)
        n_dir = 10.0 if termo_tecnico in ["Side-onshore", "Side-shore"] else (5.5 if termo_tecnico == "Onshore puro" else (4.0 if termo_tecnico == "Side-offshore" else 1.0))
        n_chop = 10.0 if is_lagoa else (9.0 if altura <= 0.8 else (6.5 if altura <= 1.4 else 4.5))

        if 14 <= vento_nos <= 26:
            positivos.append(f"Vento constante na faixa ideal ({vento_nos:.0f} nós)")
        else:
            negativos.append(f"Vento fora da faixa confortável ({vento_nos:.0f} nós)")

        if delta_rajada_nos <= 5:
            positivos.append("Fluxo de ar liso e estável")
        else:
            negativos.append(f"Rajadas chegando a {rajada_nos:.0f} nós")
            alerta_hero = f"Rajadas de até {rajada_nos:.0f} nós • Cuidado ao entrar e pousar"

        if termo_tecnico in ["Side-onshore", "Side-shore"]:
            positivos.append(f"Vento {vento_frase.lower()}")
        else:
            negativos.append(f"Vento {vento_frase.lower()}")

        if is_lagoa:
            positivos.append("Água lisa (Flatwater) ideal para manobras")
            if alerta_hero.startswith("Sem alertas"):
                alerta_hero = "Lagoa de água lisa (Flatwater) • Atenção ao espaço de decolagem na margem"
        elif altura >= 1.0:
            alerta_hero = "Mar mais mexido perto da beira • Cuidado ao entrar"

        nota = (n_vento * 0.35) + (n_rajada * 0.25) + (n_dir * 0.25) + (n_chop * 0.15)

        if termo_tecnico == "Offshore puro" and not is_lagoa:
            kill_switch_ativo = True
            score_teto = 2.0
            alerta_hero = "Vento soprando da terra para o mar • Risco alto de afastar"
        elif delta_rajada_nos > 12:
            kill_switch_ativo = True
            score_teto = 3.0
            alerta_hero = f"Rajadas muito fortes ({rajada_nos:.0f} nós) • Risco de perder o controle"

    elif esporte == "surf":
        n_altura = 9.5 if 0.6 <= altura <= 1.8 else (max(2.5, (altura / 0.6) * 6.5) if altura < 0.6 else 5.0)
        n_periodo = 9.5 if periodo >= 10 else max(3.5, (periodo / 10.0) * 6.5)
        n_vento = 10.0 if "Offshore" in termo_tecnico and vento_nos <= 14 else (7.5 if "Side" in termo_tecnico and vento_nos <= 11 else max(2.5, 6.0 - (vento_nos / 4.0)))
        n_pot = 9.0 if potencia_kw >= 4.5 else 6.5

        if 0.6 <= altura <= 1.8:
            positivos.append(f"Ondas com boa formação ({altura_corpo.lower()})")
        else:
            negativos.append(f"Ondulação pequena ({altura_corpo.lower()})")

        if periodo >= 10:
            positivos.append(periodo_frase)
        else:
            negativos.append(periodo_frase)

        if "Offshore" in termo_tecnico or vento_nos <= 9:
            positivos.append("Brisa suave, sem atrapalhar a parede da onda")
        else:
            negativos.append(f"Vento {vento_frase.lower()}")

        nota = (n_altura * 0.25) + (n_periodo * 0.25) + (n_vento * 0.25) + (n_pot * 0.25)
        if mare < 0.7:
            alerta_hero = "Maré baixando: atenção perto das pedras e bancos rasos"
        elif "Onshore" in termo_tecnico:
            alerta_hero = "Vento direto na praia deixa as séries mais mexidas e curtas"

    elif esporte == "natacao":
        n_onda = 10.0 if is_lagoa else (9.5 if altura <= 0.5 else (6.5 if altura <= 0.9 else 2.0))
        n_vento = 9.5 if vento_nos <= 8 else (6.5 if vento_nos <= 13 else 2.0)
        nota = (n_onda * 0.45) + (n_vento * 0.35) + 1.8
        positivos.append("Água lisa sem ondas" if is_lagoa else ("Água tranquila" if altura <= 0.6 else "Ondulação moderada"))
        if vento_nos > 15 or (not is_lagoa and altura >= 1.4):
            kill_switch_ativo = True
            score_teto = 2.0
            alerta_hero = "Mar agitado e vento forte • Evite entrar sem apoio"

    else:  # SUP
        n_vento = 9.5 if vento_nos <= 7 else (6.5 if vento_nos <= 11 else 1.5)
        n_onda = 10.0 if is_lagoa else (9.5 if altura <= 0.5 else (6.0 if altura <= 0.8 else 2.0))
        nota = (n_vento * 0.55) + (n_onda * 0.45)
        positivos.append("Água lisa (Lagoa) ideal para remar" if is_lagoa else ("Pouco vento para remar" if vento_nos <= 8 else "Vento moderado"))
        if vento_nos > 14:
            kill_switch_ativo = True
            score_teto = 2.5
            alerta_hero = "Vento forte demais para SUP • Risco de ser arrastado"

    nota_final = round(min(nota, score_teto), 1) if kill_switch_ativo else round(max(0.5, min(10.0, nota)), 1)

    if kill_switch_ativo:
        selo_hero = "MELHOR NÃO ENTRAR AGORA"
        rotulo_curto = "Perigo"
        badge_hex = "#C0392B"
        traducao_1_linha = alerta_hero
    elif nota_final >= 8.0:
        selo_hero = "CONDIÇÃO CLÁSSICA"
        rotulo_curto = "Clássico"
        badge_hex = "#1E824C"
        traducao_1_linha = (
            "Alinhamento clássico: vento constante e água lisa para velejar no máximo rendimento."
            if (esporte == "kite" and is_lagoa) else (
                "Alinhamento clássico: vento constante e lateral para velejar no máximo rendimento."
                if esporte == "kite" else "Séries longas, organizadas e com vento favorável para aproveitar cada onda."
            )
        )
    elif nota_final >= 6.0:
        selo_hero = "BOM PARA VELEJAR" if esporte == "kite" else ("BOM PARA EVOLUIR" if esporte == "surf" else "ÓTIMO PARA ENTRAR")
        rotulo_curto = "Bom"
        badge_hex = "#2980B9"
        traducao_1_linha = (
            "Vento constante em lagoa de água lisa, ótimo para velejar sem sufoco."
            if (esporte == "kite" and is_lagoa) else (
                "Vento constante e lateral, ótimo para velejar sem sufoco."
                if esporte == "kite" else ("Ondas médias e espaçadas, fáceis de entrar sem susto." if esporte == "surf" else "Condições equilibradas e seguras para entrar na água.")
            )
        )
    elif nota_final >= 4.0:
        selo_hero = "PRATICÁVEL COM ATENÇÃO"
        rotulo_curto = "Ressalvas"
        badge_hex = "#D68910"
        if esporte == "kite":
            traducao_1_linha = f"Vento {vento_frase.lower()}, com rajadas de até {rajada_nos:.0f} nós; exige atenção no ajuste."
        elif esporte == "surf":
            traducao_1_linha = f"{altura_corpo}, mas o vento {vento_frase.lower()} deixa a parede mais mexida."
        else:
            traducao_1_linha = "Superfície um pouco balançada; prefira horários com menos vento e fique próximo à margem."
    else:
        selo_hero = "MELHOR DEIXAR PARA DEPOIS"
        rotulo_curto = "Fraco"
        badge_hex = "#7F8C8D"
        traducao_1_linha = "Falta de vento ou ondulação fora da faixa ideal para aproveitar a sessão agora."

    vento_simples = (
        f"Vento moderado ({vento_nos:.0f} nós, rajadas até {rajada_nos:.0f})"
        if rajada_nos >= 14 else ("Brisa suave, sem atrapalhar" if vento_nos <= 9 else f"Vento de {vento_nos:.0f} nós")
    )

    return {
        "score": nota_final,
        "selo_hero": selo_hero,
        "rotulo_curto": rotulo_curto,
        "badge_hex": badge_hex,
        "traducao_1_linha": traducao_1_linha,
        "equipamento_curto": recomendar_equipamento_detalhado(esporte, vento_nos, altura),
        "alerta_hero": alerta_hero,
        "altura_corpo": altura_corpo,
        "vento_frase": vento_frase,
        "vento_simples": vento_simples,
        "forca_onda_frase": forca_onda_frase,
        "periodo_frase": periodo_frase,
        "positivos": positivos,
        "negativos": negativos,
    }
