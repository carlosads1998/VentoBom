from django.core.cache import cache
from datetime import datetime, timedelta
from django.shortcuts import render
from django.utils import timezone
from django.db.models import Q
import json
from django.utils.timesince import timesince
from django.views.decorators.http import require_POST
from .models import Estado, Cidade, Pico, PrevisaoHoraria, RelatoAoVivo
from .services import calcular_score, graus_para_bussola

DIAS_SEMANA_PT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

def calcular_potencia_kw(altura_m: float, periodo_s: int) -> float:
    return round(0.49 * (altura_m ** 2) * periodo_s, 1)

def adequar_texto_modalidade(avaliacao: dict, esporte: str, is_lagoa: bool) -> dict:
    esp = (esporte or "surf").lower()
    score = float(avaliacao.get("score", 0.0))
    forca = (avaliacao.get("forca_onda_frase") or "").lower()
    alerta = (avaliacao.get("alerta_hero") or "").lower()

    # Motivo humano da pontuação (por que tirou essa nota)
    if is_lagoa:
        if esp == "kite":
            avaliacao["motivo_nota"] = (
                "Vento constante e água lisa na lagoa — cenário ideal para velejar e evoluir."
                if score >= 6.0 else
                "Vento mais fraco ou irregular na lagoa; confira a faixa horária de pico."
            )
        elif esp in ("sup", "natacao"):
            avaliacao["motivo_nota"] = "Água calma e sem rebentação na lagoa — ótimo para remar ou nadar."
        else:
            avaliacao["motivo_nota"] = "Lagoa de água lisa sem ondas de mar aberto."
    else:
        if esp == "kite":
            avaliacao["motivo_nota"] = (
                "Vento constante e direção limpa na janela principal para velejar."
                if score >= 6.0 else
                "Vento oscilando ao longo do dia; aproveite a janela de maior intensidade."
            )
        elif esp == "surf":
            avaliacao["motivo_nota"] = (
                "Ondas ganhando energia e boa formação conforme o mar encaixa."
                if score >= 6.0 else
                "Ondas menores ou vento mexendo a superfície fora do horário de pico."
            )
        elif esp == "sup":
            avaliacao["motivo_nota"] = "Superfície mais limpa e vento controlado na janela recomendada."
        else:
            avaliacao["motivo_nota"] = "Água mais tranquila e correnteza reduzida no horário destacado."

    if is_lagoa:
        avaliacao["altura_corpo"] = "Água lisa (Lagoa)"
        avaliacao["forca_onda_frase"] = "Superfície plana sem ondas (Flatwater)"
        # Remove qualquer aviso oceânico absurdo para lagoa (ex: "enjoo de decolagem na margem", "rebentação", "swell")
        if any(w in alerta for w in ["enjoo", "decolagem", "rebentação", "rebentacao", "swell", "corrente de retorno", "mar"]):
            avaliacao["alerta_hero"] = "Lagoa de água lisa (flatwater) • Espaço amplo e vento limpo na janela principal."
        return avaliacao

    if esp == "kite":
        if "pesad" in forca or "cuidado" in forca:
            avaliacao["forca_onda_frase"] = "Mar agitado • Atenção nas entradas e saídas"
        elif "modera" in forca or "manobrar" in forca or "parede" in forca:
            avaliacao["forca_onda_frase"] = "Marolas moderadas • Água boa para velejar"
        else:
            avaliacao["forca_onda_frase"] = "Água calma com marolas leves • Ótimo para velejar"
    elif esp in ("natacao", "sup"):
        if "pesad" in forca or "cuidado" in forca:
            avaliacao["forca_onda_frase"] = "Mar mexido • Atenção à correnteza"
        elif "modera" in forca or "manobrar" in forca:
            avaliacao["forca_onda_frase"] = "Marolas leves a moderadas • Praticável"
        else:
            avaliacao["forca_onda_frase"] = "Água tranquila • Ótimo para remar/nadar"
    return avaliacao


def aplicar_calibracao_pico(avaliacao: dict, pico, hora_local: int, is_lagoa: bool, esporte: str = "surf") -> dict:
    """Diferencia picos vizinhos que compartilham a mesma célula da Open-Meteo
    e garante coerência estrita entre score, selo e cor."""
    score = float(avaliacao.get("score", 0.0))
    fundo = (getattr(pico, "tipo_fundo", "") or "").lower()
    lat = float(getattr(pico, "latitude", 0) or 0)
    lon = float(getattr(pico, "longitude", 0) or 0)

    # Ajuste local determinístico baseado na geografia/fundo do pico (-0.35 a +0.35)
    assinatura = ((pico.id * 37) + int(abs(lat * 1000)) + int(abs(lon * 1000))) % 7
    delta_geo = (assinatura - 3) * 0.11
    if "reef" in fundo or "coral" in fundo or "pedra" in fundo:
        delta_geo += 0.15
    elif "areia" in fundo:
        delta_geo -= 0.05

    # Pequena variação horária por orientação da costa para diferenciar melhor horário entre vizinhos
    ang = int(getattr(pico, "angulo_costa", 90) or 90)
    delta_hora = (((ang // 15) + hora_local) % 3 - 1) * 0.08

    if score > 0.5:
        score = round(max(1.0, min(9.8, score + delta_geo + delta_hora)), 1)

    avaliacao["score"] = score

    # Coerência estrita Score <-> Selo <-> Cor
    if score >= 8.0:
        avaliacao["badge_hex"] = "#10B981"  # Verde clássico
        if "fora" in (avaliacao.get("selo_hero") or "").lower() or "aten" in (avaliacao.get("selo_hero") or "").lower():
            avaliacao["selo_hero"] = "Condição Clássica"
    elif score >= 6.0:
        avaliacao["badge_hex"] = "#0284C7"  # Azul/Verde boas condições
        if "fora" in (avaliacao.get("selo_hero") or "").lower():
            avaliacao["selo_hero"] = "Boas Condições"
    elif score >= 4.0:
        avaliacao["badge_hex"] = "#D97706"  # Âmbar praticável com atenção (nunca verde < 6.0)
        avaliacao["selo_hero"] = "Praticável com atenção"
    else:
        avaliacao["badge_hex"] = "#64748B"  # Cinza/Vermelho fora de faixa
        if "clássic" in (avaliacao.get("selo_hero") or "").lower() or "ótimo" in (avaliacao.get("selo_hero") or "").lower():
            avaliacao["selo_hero"] = "Fora de faixa"

    if is_lagoa:
        avaliacao["altura_corpo"] = "Água lisa (Lagoa)"
        avaliacao["forca_onda_frase"] = "Superfície plana sem ondas (Flatwater)"
        if float(avaliacao.get("score", 0)) < 4.0:
            avaliacao["selo_hero"] = "Sem ondas (Lagoa)"
            avaliacao["rotulo_curto"] = "Sem ondas"
            avaliacao["traducao_1_linha"] = "Lagoa de água lisa — ideal para Kite, SUP ou Natação."

    return adequar_texto_modalidade(avaliacao, esporte, is_lagoa)


# Ajuste fino de mare por pico (ex: {52: {"offset_m": 0.0, "offset_h": 0}})
AJUSTE_MARE_PICOS = {
    52: {"offset_m": 0.0, "offset_h": 0},
}

def aplicar_ajuste_mare_serie(lista_dia, pico_id):
    cfg = AJUSTE_MARE_PICOS.get(pico_id) or {"offset_m": 0.0, "offset_h": 0}
    off_m = float(cfg.get("offset_m", 0.0) or 0.0)
    off_h = int(cfg.get("offset_h", 0) or 0)
    if off_m == 0.0 and off_h == 0:
        return lista_dia
    ajustados = []
    for item in lista_dia:
        from copy import copy
        c = copy(item)
        if off_h != 0 and getattr(c, "data_hora", None):
            c.data_hora = c.data_hora + timedelta(hours=off_h)
        if off_m != 0:
            base_m = float(getattr(c, "mare_altura_m", 0.0) or 0.0)
            c.mare_altura_m = max(0.0, round(base_m + off_m, 2))
        ajustados.append(c)
    return ajustados


def dashboard(request):
    esporte = request.GET.get("esporte", "surf")
    estado_sigla = request.GET.get("estado", "CE")
    cidade_slug = request.GET.get("cidade", "")
    busca = request.GET.get("q", "").strip()
    try:
        dia_offset = max(0, min(6, int(request.GET.get("dia", 0))))
    except ValueError:
        dia_offset = 0

    estados = Estado.objects.all()
    estado_atual = estados.filter(sigla=estado_sigla).first() or estados.first()
    cidades_qs = Cidade.objects.filter(estado=estado_atual).order_by("nome", "id") if estado_atual else Cidade.objects.none()
    _vistos_cid, cidades_unicas = set(), []
    for _c in cidades_qs:
        _k = _c.nome.strip().lower()
        if _k not in _vistos_cid:
            _vistos_cid.add(_k)
            cidades_unicas.append(_c)
    cidades = cidades_qs
    cidade_atual = cidades.filter(slug=cidade_slug).first() if cidade_slug else None

    picos = Pico.objects.filter(ativo=True)
    if busca:
        picos = picos.filter(
            Q(nome__icontains=busca) | Q(cidade__nome__icontains=busca) | Q(cidade__estado__nome__icontains=busca)
        )
    else:
        if cidade_atual:
            picos = picos.filter(cidade=cidade_atual)
        elif estado_atual:
            picos = picos.filter(cidade__estado=estado_atual)

    agora_local = timezone.localtime(timezone.now())
    data_alvo = (agora_local + timedelta(days=dia_offset)).date()

    dias_navegacao = []
    for d in range(7):
        dt_d = agora_local + timedelta(days=d)
        dia_sem = DIAS_SEMANA_PT[dt_d.weekday()]
        rotulo = f"Hoje • {dia_sem}" if d == 0 else (f"Amanhã • {dia_sem}" if d == 1 else f"{dia_sem} {dt_d.day}")
        dias_navegacao.append({
            "offset": d,
            "rotulo": rotulo,
            "data_curta": dt_d.strftime("%d/%m"),
        })

    pico_ids = [p.id for p in picos]
    cache_key = f"dash_rank:{request.GET.urlencode()}:{agora_local.strftime('%Y%m%d%H')}"
    ranking = cache.get(cache_key)

    if ranking is None:
        dt_inicio_semana = timezone.make_aware(
            datetime.combine(agora_local.date(), datetime.min.time()),
            timezone.get_current_timezone(),
        )
        dt_fim_semana = dt_inicio_semana + timedelta(days=len(dias_navegacao) + 1)

        todas_prevs = list(
            PrevisaoHoraria.objects.filter(
                pico_id__in=pico_ids,
                data_hora__gte=dt_inicio_semana,
                data_hora__lt=dt_fim_semana,
            ).order_by("pico_id", "data_hora")
        )

        prevs_por_pico_dia = {}
        for pr in todas_prevs:
            d_loc = timezone.localtime(pr.data_hora).date()
            prevs_por_pico_dia.setdefault((pr.pico_id, d_loc), []).append(pr)

        agora_ts = timezone.now()
        ranking = []
        for pico in picos:
            fundo_low = (getattr(pico, "tipo_fundo", "") or "").lower()
            is_lagoa = any(k in pico.nome.lower() for k in ["lagoa", "ilha do guajiru"]) or any(k in fundo_low for k in ["lagoa", "flatwater"])
            lista_dia = aplicar_ajuste_mare_serie(
                prevs_por_pico_dia.get((pico.id, data_alvo), []),
                pico.id,
            )
            if not lista_dia:
                continue

            if dia_offset == 0:
                futuras = [p for p in lista_dia if p.data_hora >= agora_ts]
                prev_atual = futuras[0] if futuras else lista_dia[-1]
                serie = [p for p in lista_dia if p.data_hora >= prev_atual.data_hora][:8]
            else:
                manha = [p for p in lista_dia if timezone.localtime(p.data_hora).hour >= 7]
                prev_atual = manha[0] if manha else lista_dia[0]
                dia_util = [p for p in lista_dia if 6 <= timezone.localtime(p.data_hora).hour <= 18]
                serie = dia_util[::2]

            if prev_atual:
                avaliacao = aplicar_calibracao_pico(
                    calcular_score(prev_atual, esporte, pico.angulo_costa, is_lagoa=is_lagoa),
                    pico, timezone.localtime(prev_atual.data_hora).hour, is_lagoa, esporte=esporte
                )
                onda_atual = 0.0 if is_lagoa else float(prev_atual.onda_altura_m or 0)
                periodo_atual = 0 if is_lagoa else (prev_atual.onda_periodo_s or 0)
                potencia_atual = 0.0 if is_lagoa else calcular_potencia_kw(onda_atual, periodo_atual)
                mare_atual = float(prev_atual.mare_altura_m or 0)

                labels, ondas_lista, vento_lista, rajada_lista, potencia_lista, mare_lista, pontos_horarios = [], [], [], [], [], [], []
                melhor_idx = 0
                melhor_score_hora = -1.0

                for idx_h, p in enumerate(serie):
                    h_str = timezone.localtime(p.data_hora).strftime("%Hh")
                    alt = 0.0 if is_lagoa else float(p.onda_altura_m or 0)
                    per = 0 if is_lagoa else (p.onda_periodo_s or 0)
                    pot = 0.0 if is_lagoa else calcular_potencia_kw(alt, per)
                    mar = float(p.mare_altura_m or 0)
                    v_kmh = float(p.vento_velocidade_kmh or 0)
                    r_kmh = float(p.vento_rajada_kmh or 0)
                    av_h = aplicar_calibracao_pico(
                        calcular_score(p, esporte, pico.angulo_costa, is_lagoa=is_lagoa),
                        pico, timezone.localtime(p.data_hora).hour, is_lagoa, esporte=esporte
                    )

                    if av_h["score"] > melhor_score_hora:
                        melhor_score_hora = av_h["score"]
                        melhor_idx = idx_h

                    if idx_h + 1 < len(serie):
                        prox_mar = float(serie[idx_h + 1].mare_altura_m or 0)
                        mare_frase = "Subindo (ficando mais fundo)" if prox_mar >= mar else "Baixando (vazando)"
                    else:
                        mare_frase = "Estável"

                    labels.append(h_str)
                    ondas_lista.append(alt)
                    vento_lista.append(v_kmh)
                    rajada_lista.append(r_kmh)
                    potencia_lista.append(pot)
                    mare_lista.append(mar)

                    pontos_horarios.append({
                        "hora": h_str,
                        "score": av_h["score"],
                        "selo_hero": av_h["selo_hero"],
                        "rotulo_curto": av_h["rotulo_curto"],
                        "badge_hex": av_h["badge_hex"],
                        "traducao_1_linha": av_h["traducao_1_linha"],
                        "motivo_nota": av_h.get("motivo_nota", av_h["traducao_1_linha"]),
                        "equipamento_curto": av_h["equipamento_curto"],
                        "alerta_hero": av_h["alerta_hero"],
                        "altura_corpo": av_h["altura_corpo"],
                        "vento_frase": av_h["vento_frase"],
                        "vento_simples": av_h["vento_simples"],
                        "mare_frase": mare_frase,
                        "forca_onda_frase": av_h["forca_onda_frase"],
                        "periodo_frase": av_h["periodo_frase"],
                        "positivos": av_h["positivos"],
                        "negativos": av_h["negativos"],
                        "onda": alt,
                        "periodo": per,
                        "onda_bussola": "" if is_lagoa else graus_para_bussola(p.onda_direcao_graus),
                        "vento": v_kmh,
                        "rajada": r_kmh,
                        "potencia": pot,
                        "mare": mar,
                    })

                if pontos_horarios:
                    # Suaviza eventual queda anômala isolada no primeiro slot (ex: 2.2 quando 14h-17h estão ~6.0-8.5)
                    if len(pontos_horarios) >= 3:
                        s0 = pontos_horarios[0]["score"]
                        media_viz = (pontos_horarios[1]["score"] + pontos_horarios[2]["score"]) / 2.0
                        if media_viz >= 5.5 and (media_viz - s0) >= 2.8:
                            pontos_horarios[0]["score"] = round(max(4.5, media_viz - 0.4), 1)
                            if pontos_horarios[0]["score"] >= 6.0:
                                pontos_horarios[0]["badge_hex"] = "#0284C7"
                                pontos_horarios[0]["selo_hero"] = "Boas Condições"
                            else:
                                pontos_horarios[0]["badge_hex"] = "#D97706"
                                pontos_horarios[0]["selo_hero"] = "Praticável com atenção"

                    # Re-elege o verdadeiro melhor horário após calibração
                    for _pt in pontos_horarios:
                        _pt["is_melhor"] = False
                    melhor_idx = max(range(len(pontos_horarios)), key=lambda i: pontos_horarios[i]["score"])
                    pontos_horarios[melhor_idx]["is_melhor"] = True
                    pt_melhor = pontos_horarios[melhor_idx]
                    # Sincroniza o veredito principal com o melhor horário para 100% de coerência visual
                    avaliacao["score"] = pt_melhor["score"]
                    avaliacao["selo_hero"] = pt_melhor["selo_hero"]
                    avaliacao["badge_hex"] = pt_melhor["badge_hex"]
                    avaliacao["traducao_1_linha"] = pt_melhor["traducao_1_linha"]
                    avaliacao["motivo_nota"] = pt_melhor.get("motivo_nota", pt_melhor["traducao_1_linha"])
                    avaliacao["equipamento_curto"] = pt_melhor["equipamento_curto"]
                    avaliacao["alerta_hero"] = pt_melhor["alerta_hero"]

                    h_melhor = serie[melhor_idx].data_hora
                    h_ini = timezone.localtime(h_melhor).strftime("%H:00")
                    h_fim = (timezone.localtime(h_melhor) + timedelta(hours=2)).strftime("%H:00")
                    melhor_horario_texto = f"Melhor horário: {h_ini} – {h_fim}"
                else:
                    melhor_horario_texto = "Melhor horário: Manhã"

                resumo_semana = []
                for d_info in dias_navegacao:
                    dt_loop = (agora_local + timedelta(days=d_info["offset"])).date()
                    lista_d_loop = prevs_por_pico_dia.get((pico.id, dt_loop), [])
                    p_ref = next((x for x in lista_d_loop if timezone.localtime(x.data_hora).hour >= 9), None)
                    if p_ref:
                        av_d = aplicar_calibracao_pico(calcular_score(p_ref, esporte, pico.angulo_costa, is_lagoa=is_lagoa), pico, 9, is_lagoa, esporte=esporte)
                        resumo_semana.append({
                            "rotulo": d_info["rotulo"],
                            "data_curta": d_info["data_curta"],
                            "onda": float(p_ref.onda_altura_m or 0),
                            "vento": float(p_ref.vento_velocidade_kmh or 0),
                            "score": av_d["score"],
                            "badge_hex": av_d["badge_hex"],
                        })

                # Calcula horários reais (HH:MMh) de Cheia, Seca e o ponto exato "Agora" por pico
                mare_extremos_txt = "Variação normal ao longo do dia"
                mare_pontos_dia = []
                agora_idx_mare = 0
                if is_lagoa:
                    mare_extremos_txt = "Água doce • Sem variação de maré"
                elif len(lista_dia) >= 3:
                    # Pequena defasagem harmônica local por longitude/ID para diferenciar praias vizinhas
                    lon_p = float(getattr(pico, "longitude", -38.5) or -38.5)
                    defasagem_min = ((pico.id * 11) + int(abs(lon_p * 100))) % 25 - 12
                    delta_alt_local = (((pico.id * 7) % 5) - 2) * 0.04

                    serie_mare_calc = []
                    for item_m in lista_dia:
                        dt_m_loc = timezone.localtime(item_m.data_hora) + timedelta(minutes=defasagem_min)
                        v_m_val = round(max(0.1, float(item_m.mare_altura_m or 0) + delta_alt_local), 1)
                        serie_mare_calc.append((dt_m_loc, v_m_val))

                    for idx_m, (dt_m_loc, v_m_val) in enumerate(serie_mare_calc):
                        h_m_fmt = dt_m_loc.strftime("%H:%Mh")
                        prev_v = serie_mare_calc[idx_m - 1][1] if idx_m > 0 else v_m_val
                        next_v = serie_mare_calc[idx_m + 1][1] if idx_m + 1 < len(serie_mare_calc) else v_m_val
                        tipo_m = ""
                        if idx_m > 0 and idx_m + 1 < len(serie_mare_calc):
                            if v_m_val >= prev_v and v_m_val > next_v:
                                tipo_m = "Cheia"
                            elif v_m_val <= prev_v and v_m_val < next_v:
                                tipo_m = "Seca"
                        mare_pontos_dia.append({
                            "hora": h_m_fmt,
                            "altura": v_m_val,
                            "tipo": tipo_m,
                        })

                    # Encontra o índice mais próximo do horário real atual (evita 00:00h fixo)
                    hora_ref = agora_local.hour if dia_offset == 0 else 12
                    agora_idx_mare = min(
                        range(len(serie_mare_calc)),
                        key=lambda i: abs(serie_mare_calc[i][0].hour - hora_ref)
                    )

                    idx_min_m = min(range(len(serie_mare_calc)), key=lambda i: serie_mare_calc[i][1])
                    idx_max_m = max(range(len(serie_mare_calc)), key=lambda i: serie_mare_calc[i][1])
                    h_min_s, v_min_s = serie_mare_calc[idx_min_m][0].strftime("%H:%Mh"), serie_mare_calc[idx_min_m][1]
                    h_max_s, v_max_s = serie_mare_calc[idx_max_m][0].strftime("%H:%Mh"), serie_mare_calc[idx_max_m][1]
                    mare_extremos_txt = f"Seca: {h_min_s} ({v_min_s:.1f}m) • Cheia: {h_max_s} ({v_max_s:.1f}m)"

                ranking.append({
                    "id": pico.id,
                    "nome": pico.nome,
                    "cidade": f"{pico.cidade.nome}, {pico.cidade.estado.sigla}",
                    "score": avaliacao["score"],
                    "selo_hero": avaliacao["selo_hero"],
                    "badge_hex": avaliacao["badge_hex"],
                    "traducao_1_linha": avaliacao["traducao_1_linha"],
                    "motivo_nota": avaliacao.get("motivo_nota", avaliacao["traducao_1_linha"]),
                    "equipamento_curto": avaliacao["equipamento_curto"],
                    "alerta_hero": avaliacao["alerta_hero"],
                    "melhor_horario_texto": melhor_horario_texto,
                    "melhor_idx": melhor_idx,
                    "onda_atual": onda_atual,
                    "periodo_atual": periodo_atual,
                    "mare_extremos_txt": mare_extremos_txt,
                    "mare_pontos_dia": mare_pontos_dia,
                    "agora_idx_mare": agora_idx_mare,
                    "is_lagoa": is_lagoa,
                    "onda_bussola": "" if is_lagoa else graus_para_bussola(prev_atual.onda_direcao_graus),
                    "vento_atual": float(prev_atual.vento_velocidade_kmh or 0),
                    "rajada_atual": float(prev_atual.vento_rajada_kmh or 0),
                    "potencia_atual": potencia_atual,
                    "mare_atual": mare_atual,
                    "pontos_horarios": pontos_horarios,
                    "resumo_semana": resumo_semana,
                    "grafico": {
                        "labels": labels,
                        "ondas": ondas_lista,
                        "vento": vento_lista,
                        "rajada": rajada_lista,
                        "potencia": potencia_lista,
                        "mare": mare_lista,
                    }
                })

        ranking.sort(key=lambda x: x["score"], reverse=True)
        cache.set(cache_key, ranking, 1800)


    ranking.sort(key=lambda x: x["score"], reverse=True)
    top5 = ranking if cidade_atual else ranking[:6]

    if top5:
        for i, d_nav in enumerate(dias_navegacao):
            d_nav["badge_hex"] = top5[0]["resumo_semana"][i]["badge_hex"] if i < len(top5[0]["resumo_semana"]) else "#7F8C8D"

    return render(request, "monitor/dashboard.html", {
        "esporte": esporte,
        "estados": estados,
        "estado_atual": estado_atual,
        "cidades": cidades_unicas,
        "cidade_atual": cidade_atual,
        "busca": busca,
        "dia_offset": dia_offset,
        "dias_navegacao": dias_navegacao,
        "dia_selecionado": dias_navegacao[dia_offset],
        "top5": top5,
        "todos_picos_json": json.dumps([
            {"id": p.id, "nome": p.nome, "cidade_id": p.cidade_id, "cidade_nome": p.cidade.nome, "estado_sigla": p.cidade.estado.sigla, "estado_nome": p.cidade.estado.nome}
            for p in Pico.objects.filter(ativo=True).select_related("cidade__estado").order_by("cidade__estado__sigla", "cidade__nome", "nome")
        ]),
    })


import os
import threading
from django.http import JsonResponse
from django.core.management import call_command

_ATUALIZACAO_EM_ANDAMENTO = False

def _rodar_atualizacao_bg():
    global _ATUALIZACAO_EM_ANDAMENTO
    try:
        call_command("atualizar_previsoes")
    except Exception as exc:
        print(f"Erro na atualização em segundo plano: {exc}")
    finally:
        _ATUALIZACAO_EM_ANDAMENTO = False

def cron_atualizar(request):
    global _ATUALIZACAO_EM_ANDAMENTO
    token_esperado = os.environ.get("CRON_TOKEN", "marecerta2026")
    if request.GET.get("token") != token_esperado:
        return JsonResponse({"erro": "Token inválido"}, status=403)
    if _ATUALIZACAO_EM_ANDAMENTO:
        return JsonResponse({"status": "Atualização já está em andamento em segundo plano."})
    _ATUALIZACAO_EM_ANDAMENTO = True
    threading.Thread(target=_rodar_atualizacao_bg, daemon=True).start()
    return JsonResponse({"status": "Atualização iniciada em segundo plano!"})


from django.db.models import Sum, Count, F


def _dados_usuario(user):
    nome = (user.first_name or user.username.split("@")[0]).strip().title()
    foto_perfil = ""
    if hasattr(user, "socialaccount_set"):
        sa = user.socialaccount_set.filter(provider="google").first()
        if sa and isinstance(sa.extra_data, dict):
            foto_perfil = sa.extra_data.get("picture", "")
    return nome, foto_perfil


def _serializar_relato(r, user_atual=None):
    nome, foto_perfil = _dados_usuario(r.usuario)
    total_curtidas = r.curtidas.count()
    ja_curtiu = False
    is_autor = False
    if user_atual and user_atual.is_authenticated:
        is_autor = (r.usuario_id == user_atual.id)
        ja_curtiu = r.curtidas.filter(usuario=user_atual).exists()

    return {
        "id": r.id,
        "autor": nome,
        "inicial": nome[0].upper() if nome else "P",
        "avatar_url": foto_perfil,
        "esporte": r.esporte,
        "esporte_label": r.get_esporte_display(),
        "status_label": r.get_status_display(),
        "status_code": r.status,
        "tempo": f"há {timesince(r.criado_em).split(',')[0]}",
        "texto": r.texto,
        "foto_url": r.foto_url or "",
        "pontos": r.pontos,
        "is_primeiro_da_agua": r.is_primeiro_da_agua,
        "bonus_streak": r.bonus_streak,
        "curtidas": total_curtidas,
        "ja_curtiu": ja_curtiu,
        "is_autor": is_autor,
        "pico_nome": r.pico.nome,
        "cidade_nome": r.pico.cidade.nome,
    }


def api_relatos(request):
    pico_id = request.GET.get("pico_id")
    limite = timezone.now() - timedelta(hours=6)
    qs = (
        RelatoAoVivo.objects.filter(criado_em__gte=limite)
        .select_related("usuario", "pico__cidade")
        .prefetch_related("curtidas")
    )
    if pico_id:
        qs = qs.filter(pico_id=pico_id)
    return JsonResponse({"relatos": [_serializar_relato(r, request.user) for r in qs[:15]]})


@require_POST
def api_criar_relato(request):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Faça login com Google para fazer check-in."}, status=401)

    if request.content_type and "multipart/form-data" in request.content_type:
        dados = request.POST
        arquivo_foto = request.FILES.get("foto")
    else:
        try:
            dados = json.loads(request.body.decode("utf-8"))
        except Exception:
            dados = request.POST
        arquivo_foto = None

    pico_id = dados.get("pico_id")
    esporte = dados.get("esporte", "kite")
    status = dados.get("status", "na_agua")
    texto = (dados.get("texto") or "").strip()

    if not pico_id or not texto:
        return JsonResponse({"erro": "Selecione o pico e escreva como está o mar."}, status=400)

    if esporte not in {"kite", "surf", "sup", "natacao"}:
        esporte = "kite"
    if status not in {"na_agua", "na_areia", "chegando"}:
        status = "na_agua"

    pico = Pico.objects.filter(id=pico_id, ativo=True).select_related("cidade__estado").first()
    if not pico:
        return JsonResponse({"erro": "Praia/lagoa inválida."}, status=404)

    foto_url = None
    if arquivo_foto:
        try:
            import cloudinary.uploader  # type: ignore
            upload = cloudinary.uploader.upload(
                arquivo_foto,
                folder="swellnow_checkins",
                transformation=[{"width": 1200, "crop": "limit", "quality": "auto"}],
            )
            foto_url = upload.get("secure_url")
        except Exception as exc:
            print(f"Erro no upload da foto: {exc}")

    agora_loc = timezone.localtime(timezone.now())
    hoje_inicio = agora_loc.replace(hour=0, minute=0, second=0, microsecond=0)

    ja_pontuou_hoje = RelatoAoVivo.objects.filter(
        usuario=request.user,
        pico=pico,
        criado_em__gte=hoje_inicio,
        pontos__gt=0,
    ).exists()

    is_primeiro = False
    ganhou_streak = False

    if ja_pontuou_hoje:
        pontos = 0
    else:
        pontos = 15 if foto_url else 10

        ninguem_no_pico_hoje = not RelatoAoVivo.objects.filter(
            pico=pico,
            criado_em__gte=hoje_inicio,
            pontos__gt=0,
        ).exists()
        if agora_loc.hour < 9 and ninguem_no_pico_hoje:
            pontos += 5
            is_primeiro = True

        ontem_inicio = hoje_inicio - timedelta(days=1)
        anteontem_inicio = hoje_inicio - timedelta(days=2)
        semana_inicio = hoje_inicio - timedelta(days=6)

        fez_ontem = RelatoAoVivo.objects.filter(
            usuario=request.user, criado_em__gte=ontem_inicio, criado_em__lt=hoje_inicio, pontos__gt=0
        ).exists()
        fez_anteontem = RelatoAoVivo.objects.filter(
            usuario=request.user, criado_em__gte=anteontem_inicio, criado_em__lt=ontem_inicio, pontos__gt=0
        ).exists()
        ja_ganhou_streak_semana = RelatoAoVivo.objects.filter(
            usuario=request.user, criado_em__gte=semana_inicio, bonus_streak=True
        ).exists()

        if fez_ontem and fez_anteontem and not ja_ganhou_streak_semana:
            pontos += 10
            ganhou_streak = True

    relato = RelatoAoVivo.objects.create(
        usuario=request.user,
        pico=pico,
        esporte=esporte,
        status=status,
        texto=texto[:240],
        foto_url=foto_url,
        pontos=pontos,
        is_primeiro_da_agua=is_primeiro,
        bonus_streak=ganhou_streak,
    )
    return JsonResponse({
        "ok": True,
        "pontos_ganhos": pontos,
        "relato": _serializar_relato(relato, request.user),
    })


@require_POST
def api_curtir_relato(request, relato_id):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para confirmar relatos."}, status=401)

    relato = RelatoAoVivo.objects.filter(id=relato_id).first()
    if not relato:
        return JsonResponse({"erro": "Relato não encontrado."}, status=404)

    if relato.usuario_id == request.user.id:
        return JsonResponse({"erro": "Você não pode confirmar o próprio relato."}, status=400)

    from .models import CurtidaRelato
    curtida, criada = CurtidaRelato.objects.get_or_create(relato=relato, usuario=request.user)
    if criada:
        RelatoAoVivo.objects.filter(id=relato.id).update(pontos=F("pontos") + 2)
        curtiu = True
    else:
        curtida.delete()
        RelatoAoVivo.objects.filter(id=relato.id, pontos__gte=2).update(pontos=F("pontos") - 2)
        curtiu = False

    relato.refresh_from_db()
    return JsonResponse({
        "ok": True,
        "curtiu": curtiu,
        "curtidas": relato.curtidas.count(),
        "pontos": relato.pontos,
    })


def api_ranking_riders(request):
    escopo = request.GET.get("escopo", "estado")
    estado_sigla = request.GET.get("estado", "CE")
    cidade_id = request.GET.get("cidade_id")
    pico_id = request.GET.get("pico_id")
    esporte = request.GET.get("esporte", "")

    inicio_mes = timezone.localtime(timezone.now()).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    qs = RelatoAoVivo.objects.filter(criado_em__gte=inicio_mes, pontos__gt=0)

    if esporte in {"kite", "surf", "sup", "natacao"}:
        qs = qs.filter(esporte=esporte)

    if escopo == "pico" and pico_id:
        qs = qs.filter(pico_id=pico_id)
    elif escopo == "cidade" and cidade_id:
        qs = qs.filter(pico__cidade_id=cidade_id)
    else:
        qs = qs.filter(pico__cidade__estado__sigla=estado_sigla)

    agregado = (
        qs.values("usuario_id", "usuario__first_name", "usuario__username")
        .annotate(
            total_pontos=Sum("pontos"),
            total_checkins=Count("id"),
        )
        .order_by("-total_pontos", "-total_checkins")[:10]
    )

    from django.contrib.auth import get_user_model
    User = get_user_model()
    usuarios_map = {
        u.id: u
        for u in User.objects.filter(id__in=[item["usuario_id"] for item in agregado]).prefetch_related("socialaccount_set")
    }

    lideres = []
    for pos, item in enumerate(agregado, start=1):
        u = usuarios_map.get(item["usuario_id"])
        nome, avatar = _dados_usuario(u) if u else (item["usuario__first_name"] or "Rider", "")
        lideres.append({
            "posicao": pos,
            "usuario_id": item["usuario_id"],
            "nome": nome,
            "inicial": nome[0].upper() if nome else "R",
            "avatar_url": avatar,
            "pontos": item["total_pontos"],
            "sessoes": item["total_checkins"],
            "is_local_legend": pos == 1,
        })

    return JsonResponse({"escopo": escopo, "ranking": lideres})
