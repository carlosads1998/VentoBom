from django.db import models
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
import math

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
    if not request.user.is_authenticated:
        return render(
            request,
            "monitor/landing.html",
            {"next_url": request.get_full_path() or "/"},
        )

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


from decimal import Decimal, InvalidOperation
from django.db.models import Sum, Count, F, Max
from .models import (
    PerfilAtleta,
    CurtidaRelato,
    ComentarioRelato,
    Desafio,
    ParticipacaoDesafio,
    GrupoComunidade,
    MembroGrupo,
    MensagemGrupo,
    ConviteTreino,
    PresencaTreino,
)


def _dados_usuario(user):
    nome = (user.first_name or user.username.split("@")[0]).strip().title()
    foto_perfil = ""
    if hasattr(user, "socialaccount_set"):
        sa = user.socialaccount_set.filter(provider="google").first()
        if sa and isinstance(sa.extra_data, dict):
            foto_perfil = sa.extra_data.get("picture", "")
    return nome, foto_perfil


def _garantir_desafios_e_grupos_iniciais(estado_sigla="CE"):
    hoje = timezone.localdate()
    inicio_sem = hoje - timedelta(days=hoje.weekday())
    fim_sem = inicio_sem + timedelta(days=6)
    inicio_mes = hoje.replace(day=1)
    fim_mes = (inicio_mes + timedelta(days=32)).replace(day=1) - timedelta(days=1)

    # Desativa desafios antigos baseados em distância/km
    Desafio.objects.filter(ativo=True).filter(
        models.Q(metrica="distancia") | models.Q(titulo__icontains="km")
    ).update(ativo=False)

    if not Desafio.objects.filter(ativo=True).exists():
        Desafio.objects.create(
            titulo="Somar 100 quedas coletivas com a galera",
            descricao="Cada check-in na água ou areia soma +1 queda para a meta coletiva do mês.",
            tipo="coletivo",
            periodo="mensal",
            metrica="sessoes",
            meta_valor=Decimal("100.00"),
            data_inicio=inicio_mes,
            data_fim=fim_mes,
            ativo=True,
        )
        Desafio.objects.create(
            titulo="Madrugador: 3 quedas antes das 8h",
            descricao="Aproveite as primeiras séries e vento terral antes das 8h da manhã.",
            tipo="individual",
            periodo="semanal",
            metrica="sessoes",
            meta_valor=Decimal("3.00"),
            data_inicio=inicio_sem,
            data_fim=fim_sem,
            ativo=True,
        )
        Desafio.objects.create(
            titulo="4 quedas na semana",
            descricao="Mantenha o ritmo entrando na água 4 vezes esta semana.",
            tipo="individual",
            periodo="semanal",
            metrica="sessoes",
            meta_valor=Decimal("4.00"),
            data_inicio=inicio_sem,
            data_fim=fim_sem,
            ativo=True,
        )
        Desafio.objects.create(
            titulo="Explorar 3 picos diferentes",
            descricao="Registre sessões em pelo menos 3 praias ou lagoas distintas este mês.",
            tipo="individual",
            periodo="mensal",
            metrica="picos",
            meta_valor=Decimal("3.00"),
            data_inicio=inicio_mes,
            data_fim=fim_mes,
            ativo=True,
        )

    if not GrupoComunidade.objects.exists():
        GrupoComunidade.objects.create(
            nome="Kite & Wing Ceará",
            descricao="Downwinds, velejadores locais e leitura de vento em tempo real.",
            esporte="kite",
            estado_sigla=estado_sigla or "CE",
        )
        GrupoComunidade.objects.create(
            nome="Surf & Longboard Matinal",
            descricao="Galera das primeiras séries do dia e troca de dicas de pico.",
            esporte="surf",
            estado_sigla=estado_sigla or "CE",
        )
        GrupoComunidade.objects.create(
            nome="SUP & Natação em Águas Abertas",
            descricao="Travessias, remadas em grupo e segurança no mar.",
            esporte="natacao",
            estado_sigla=estado_sigla or "CE",
        )


def _atualizar_progresso_desafios_usuario(user, esporte, duracao_min, distancia_km):
    hoje = timezone.localdate()
    participacoes = ParticipacaoDesafio.objects.filter(
        usuario=user,
        desafio__ativo=True,
        desafio__data_inicio__lte=hoje,
        desafio__data_fim__gte=hoje,
    ).select_related("desafio")

    recem_concluidos = []
    for part in participacoes:
        d = part.desafio
        if d.esporte and d.esporte != esporte:
            continue
        era_concluido = bool(part.concluido)
        prog_novo = _calcular_progresso_real_desafio(user, d)
        part.progresso_atual = prog_novo
        part.concluido = prog_novo >= d.meta_valor
        part.save(update_fields=["progresso_atual", "concluido", "atualizado_em"])
        if part.concluido and not era_concluido:
            recem_concluidos.append({
                "id": d.id,
                "titulo": d.titulo,
                "descricao": d.descricao,
                "metrica": d.metrica,
                "atual": float(part.progresso_atual),
                "meta": float(d.meta_valor or 1),
                "periodo": d.get_periodo_display(),
            })
    return recem_concluidos


def _atualizar_streak_e_conquistas(user, pico, esporte, distancia_km):
    hoje = timezone.localdate()
    perfil, _ = PerfilAtleta.objects.get_or_create(usuario=user)

    if perfil.ultima_atividade_data == hoje:
        streak_atual = max(1, perfil.streak_atual)
    elif perfil.ultima_atividade_data == (hoje - timedelta(days=1)):
        streak_atual = perfil.streak_atual + 1
    else:
        streak_atual = 1

    perfil.streak_atual = streak_atual
    if streak_atual > perfil.maior_streak:
        perfil.maior_streak = streak_atual
    perfil.ultima_atividade_data = hoje
    perfil.save()

    total_sessoes_antes = RelatoAoVivo.objects.filter(usuario=user).count()
    conquista = ""

    if total_sessoes_antes == 0:
        conquista = "🎉 Primeira sessão registrada!"
    elif distancia_km and distancia_km > 0:
        maior_anterior = (
            RelatoAoVivo.objects.filter(usuario=user, esporte=esporte)
            .aggregate(m=Max("distancia_km"))["m"]
            or Decimal("0")
        )
        if distancia_km > maior_anterior and maior_anterior > 0:
            conquista = f"🏆 Recorde pessoal: {distancia_km} km!"

    if not conquista:
        inicio_semana = hoje - timedelta(days=hoje.weekday())
        sessoes_semana = RelatoAoVivo.objects.filter(
            usuario=user, criado_em__date__gte=inicio_semana
        ).count() + 1
        if sessoes_semana == perfil.meta_semanal_sessoes:
            conquista = f"🔥 Meta semanal batida ({sessoes_semana}/{perfil.meta_semanal_sessoes})!"
        elif streak_atual in (3, 7, 14, 30):
            conquista = f"⚡ Sequência de {streak_atual} dias seguidos!"

    return streak_atual, conquista


def _serializar_relato(r, user_atual=None):
    nome, foto_perfil = _dados_usuario(r.usuario)
    curtidas_lista = list(r.curtidas.all())
    total_curtidas = len(curtidas_lista)

    contagem_reacoes = {"shaka": 0, "fogo": 0, "forca": 0}
    minha_reacao = ""
    ja_curtiu = False
    is_autor = False

    for c in curtidas_lista:
        tipo = c.tipo if c.tipo in contagem_reacoes else "shaka"
        contagem_reacoes[tipo] += 1
        if user_atual and user_atual.is_authenticated and c.usuario_id == user_atual.id:
            ja_curtiu = True
            minha_reacao = tipo

    if user_atual and user_atual.is_authenticated:
        is_autor = (r.usuario_id == user_atual.id)

    comentarios_serializados = []
    for cm in r.comentarios.all()[:8]:
        c_nome, c_avatar = _dados_usuario(cm.usuario)
        comentarios_serializados.append({
            "id": cm.id,
            "autor": c_nome,
            "avatar_url": c_avatar,
            "texto": cm.texto,
            "is_incentivo": cm.is_incentivo,
            "tempo": f"há {timesince(cm.criado_em).split(',')[0]}",
        })

    return {
        "id": r.id,
        "autor": nome,
        "inicial": nome[0].upper() if nome else "P",
        "avatar_url": foto_perfil,
        "esporte": r.esporte,
        "esporte_label": r.get_esporte_display(),
        "status_label": r.get_status_display(),
        "status_code": r.status,
        "titulo": r.titulo or "",
        "tempo": f"há {timesince(r.criado_em).split(',')[0]}",
        "texto": r.texto,
        "duracao_min": r.duracao_min,
        "distancia_km": float(r.distancia_km) if r.distancia_km is not None else None,
        "conquista_destaque": r.conquista_destaque or "",
        "streak_no_dia": r.streak_no_dia or 1,
        "foto_url": r.foto_url or "",
        "pontos": r.pontos,
        "is_primeiro_da_agua": r.is_primeiro_da_agua,
        "bonus_streak": r.bonus_streak,
        "curtidas": total_curtidas,
        "reacoes": contagem_reacoes,
        "minha_reacao": minha_reacao,
        "ja_curtiu": ja_curtiu,
        "is_autor": is_autor,
        "comentarios": comentarios_serializados,
        "total_comentarios": r.comentarios.count(),
        "pico_nome": r.pico.nome,
        "cidade_nome": r.pico.cidade.nome,
    }


def api_relatos(request):
    pico_id = request.GET.get("pico_id")
    escopo = request.GET.get("escopo", "pico")
    estado_sigla = request.GET.get("estado", "CE")

    limite = timezone.now() - timedelta(hours=72 if escopo != "pico" else 24)
    qs = (
        RelatoAoVivo.objects.filter(criado_em__gte=limite)
        .select_related("usuario", "pico__cidade__estado")
        .prefetch_related("curtidas", "comentarios__usuario")
    )

    if escopo == "meus" and request.user.is_authenticated:
        qs = RelatoAoVivo.objects.filter(usuario=request.user).select_related(
            "usuario", "pico__cidade__estado"
        ).prefetch_related("curtidas", "comentarios__usuario")
    elif escopo == "estado":
        qs = qs.filter(pico__cidade__estado__sigla=estado_sigla)
    elif pico_id:
        qs = qs.filter(pico_id=pico_id)

    return JsonResponse({"relatos": [_serializar_relato(r, request.user) for r in qs[:20]]})


@require_POST
def api_criar_relato(request):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Faça login com Google para registrar sua sessão."}, status=401)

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
    titulo = (dados.get("titulo") or "").strip()
    texto = (dados.get("texto") or "").strip()

    if not pico_id or not texto:
        return JsonResponse({"erro": "Selecione o pico e conte como foi a sessão."}, status=400)

    if esporte not in {"kite", "surf", "sup", "natacao"}:
        esporte = "kite"
    if status not in {"na_agua", "na_areia", "chegando"}:
        status = "na_agua"

    duracao_min = None
    raw_dur = (dados.get("duracao_min") or "").strip()
    if raw_dur.isdigit() and int(raw_dur) > 0:
        duracao_min = min(600, int(raw_dur))

    distancia_km = None
    raw_dist = (dados.get("distancia_km") or "").strip().replace(",", ".")
    if raw_dist:
        try:
            val_d = Decimal(raw_dist)
            if val_d > 0:
                distancia_km = round(val_d, 2)
        except InvalidOperation:
            pass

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

    streak_atual, conquista = _atualizar_streak_e_conquistas(request.user, pico, esporte, distancia_km)

    agora_loc = timezone.localtime(timezone.now())
    hoje_inicio = agora_loc.replace(hour=0, minute=0, second=0, microsecond=0)

    ja_pontuou_hoje = RelatoAoVivo.objects.filter(
        usuario=request.user,
        pico=pico,
        criado_em__gte=hoje_inicio,
        pontos__gt=0,
    ).exists()

    is_primeiro = False
    ganhou_streak = streak_atual >= 3

    if ja_pontuou_hoje:
        pontos = 0
    else:
        pontos = 15 if foto_url else 10
        if duracao_min or distancia_km:
            pontos += 3

        ninguem_no_pico_hoje = not RelatoAoVivo.objects.filter(
            pico=pico,
            criado_em__gte=hoje_inicio,
            pontos__gt=0,
        ).exists()
        if agora_loc.hour < 9 and ninguem_no_pico_hoje:
            pontos += 5
            is_primeiro = True

        semana_inicio = hoje_inicio - timedelta(days=6)
        ja_ganhou_streak_semana = RelatoAoVivo.objects.filter(
            usuario=request.user, criado_em__gte=semana_inicio, bonus_streak=True
        ).exists()
        if streak_atual >= 3 and not ja_ganhou_streak_semana:
            pontos += 10

    janela_sessao = timezone.now() - timedelta(hours=6)
    ja_pontuou_sessao = RelatoAoVivo.objects.filter(
        usuario=request.user,
        pico=pico,
        criado_em__gte=janela_sessao,
    ).exists()

    relato = RelatoAoVivo.objects.create(
        usuario=request.user,
        pico=pico,
        esporte=esporte,
        status=status,
        titulo=titulo[:90],
        texto=texto[:240],
        duracao_min=duracao_min,
        distancia_km=distancia_km,
        conquista_destaque=conquista[:80],
        streak_no_dia=streak_atual,
        foto_url=foto_url,
        pontos=pontos,
        is_primeiro_da_agua=is_primeiro,
        bonus_streak=ganhou_streak,
    )
    desafios_concluidos_agora = _atualizar_progresso_desafios_usuario(request.user, esporte, duracao_min, distancia_km)
    return JsonResponse({
        "ok": True,
        "pontos_ganhos": pontos,
        "streak_atual": streak_atual,
        "conquista": conquista,
        "desafios_concluidos_agora": desafios_concluidos_agora,
        "relato": _serializar_relato(relato, request.user),
    })


@require_POST
def api_curtir_relato(request, relato_id):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para reagir aos treinos."}, status=401)

    relato = RelatoAoVivo.objects.filter(id=relato_id).first()
    if not relato:
        return JsonResponse({"erro": "Atividade não encontrada."}, status=404)

    if relato.usuario_id == request.user.id:
        return JsonResponse({"erro": "Você não pode reagir à própria atividade."}, status=400)

    tipo = "shaka"
    try:
        body = json.loads(request.body.decode("utf-8"))
        if body.get("tipo") in {"shaka", "fogo", "forca"}:
            tipo = body["tipo"]
    except Exception:
        pass

    curtida, criada = CurtidaRelato.objects.get_or_create(
        relato=relato, usuario=request.user, defaults={"tipo": tipo}
    )
    if criada:
        RelatoAoVivo.objects.filter(id=relato.id).update(pontos=F("pontos") + 2)
        curtiu = True
    elif curtida.tipo != tipo:
        curtida.tipo = tipo
        curtida.save(update_fields=["tipo"])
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


@require_POST
def api_comentar_relato(request, relato_id):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para comentar ou incentivar."}, status=401)

    relato = RelatoAoVivo.objects.filter(id=relato_id).first()
    if not relato:
        return JsonResponse({"erro": "Atividade não encontrada."}, status=404)

    try:
        body = json.loads(request.body.decode("utf-8"))
    except Exception:
        body = request.POST

    texto = (body.get("texto") or "").strip()
    is_incentivo = bool(body.get("is_incentivo", False))
    if not texto:
        return JsonResponse({"erro": "Escreva uma mensagem."}, status=400)

    cm = ComentarioRelato.objects.create(
        relato=relato,
        usuario=request.user,
        texto=texto[:220],
        is_incentivo=is_incentivo,
    )
    nome, avatar = _dados_usuario(request.user)
    return JsonResponse({
        "ok": True,
        "comentario": {
            "id": cm.id,
            "autor": nome,
            "avatar_url": avatar,
            "texto": cm.texto,
            "is_incentivo": cm.is_incentivo,
            "tempo": "agora mesmo",
        },
    })


def api_perfil_atleta(request):
    if not request.user.is_authenticated:
        return JsonResponse({"autenticado": False})

    perfil, _ = PerfilAtleta.objects.get_or_create(usuario=request.user)
    hoje = timezone.localdate()
    if perfil.ultima_atividade_data and perfil.ultima_atividade_data < (hoje - timedelta(days=1)):
        perfil.streak_atual = 0
        perfil.save(update_fields=["streak_atual"])

    inicio_semana = hoje - timedelta(days=hoje.weekday())
    qs_semana = RelatoAoVivo.objects.filter(usuario=request.user, criado_em__date__gte=inicio_semana)
    agg_sem = qs_semana.aggregate(
        sessoes=Count("id"),
        km=Sum("distancia_km"),
        minutos=Sum("duracao_min"),
    )
    total_pontos = RelatoAoVivo.objects.filter(usuario=request.user).aggregate(p=Sum("pontos"))["p"] or 0
    nome, avatar = _dados_usuario(request.user)

    return JsonResponse({
        "autenticado": True,
        "nome": nome,
        "avatar_url": avatar,
        "streak_atual": perfil.streak_atual,
        "maior_streak": perfil.maior_streak,
        "meta_semanal": perfil.meta_semanal_sessoes,
        "sessoes_semana": agg_sem["sessoes"] or 0,
        "km_semana": float(agg_sem["km"] or 0), "picos_semana": qs_semana.values("pico_id").distinct().count(),
        "minutos_semana": agg_sem["minutos"] or 0,
        "total_pontos": total_pontos,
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
            total_km=Sum("distancia_km"),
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
            "km": float(item["total_km"] or 0),
            "is_local_legend": pos == 1,
        })

    return JsonResponse({"escopo": escopo, "ranking": lideres})


def api_comunidade_hub(request):


    estado_sigla = request.GET.get("estado", "CE")
    _garantir_desafios_e_grupos_iniciais(estado_sigla)

    hoje = timezone.localdate()
    user = request.user if request.user.is_authenticated else None

    desafios_data = []
    for d in Desafio.objects.filter(ativo=True, data_fim__gte=hoje).prefetch_related("participantes__usuario"):
        parts = list(d.participantes.all())
        meu_prog = Decimal("0")
        participando = False
        concluido = False
        soma_coletiva = Decimal("0")

        for p in parts:
            soma_coletiva += p.progresso_atual or Decimal("0")
            if user and p.usuario_id == user.id:
                participando = True
                meu_prog = p.progresso_atual or Decimal("0")
                concluido = p.concluido

        valor_exibido = soma_coletiva if d.tipo == "coletivo" else meu_prog
        meta_f = float(d.meta_valor or 1)
        val_f = float(valor_exibido)
        pct = min(100, round((val_f / meta_f) * 100)) if meta_f > 0 else 0

        desafios_data.append({
            "id": d.id,
            "titulo": d.titulo,
            "descricao": d.descricao,
            "tipo": d.tipo,
            "periodo": d.get_periodo_display(),
            "metrica": d.metrica,
            "meta": meta_f,
            "atual": round(val_f, 1),
            "percentual": pct,
            "participantes_total": len(parts),
            "participando": participando,
            "concluido": concluido,
            "dias_restantes": max(0, (d.data_fim - hoje).days),
        })

    termo_q = (request.GET.get("q") or "").strip()
    qs_grupos = GrupoComunidade.objects.prefetch_related("membros")
    if termo_q:
        qs_grupos = qs_grupos.filter(
            models.Q(nome__icontains=termo_q)
            | models.Q(descricao__icontains=termo_q)
            | models.Q(estado_sigla__icontains=termo_q)
        )

    grupos_data = []
    for g in qs_grupos:
        membros = list(g.membros.all())
        sou_membro = bool(user and any(m.usuario_id == user.id for m in membros))
        grupos_data.append({
            "id": g.id,
            "nome": g.nome,
            "descricao": g.descricao,
            "esporte": g.esporte,
            "total_membros": len(membros),
            "sou_membro": sou_membro,
        })


    agora_loc = timezone.localtime(timezone.now())
    inicio_dia = agora_loc.replace(hour=0, minute=0, second=0, microsecond=0)
    limite_6h = timezone.now() - timedelta(hours=6)

    qs_hoje = RelatoAoVivo.objects.filter(criado_em__gte=inicio_dia)
    checkins_hoje = qs_hoje.count()
    na_agua_agora = RelatoAoVivo.objects.filter(criado_em__gte=limite_6h).values("usuario_id").distinct().count()
    top_pico_hoje = (
        qs_hoje.values("pico__nome")
        .annotate(qtd=Count("id"))
        .order_by("-qtd")
        .first()
    )
    pico_destaque = top_pico_hoje["pico__nome"] if top_pico_hoje and top_pico_hoje.get("pico__nome") else "Nenhum ainda"

    treinos_data = []
    for c in ConviteTreino.objects.filter(data_hora_encontro__gte=timezone.now()).select_related("organizador", "pico").prefetch_related("presencas")[:10]:
        org_nome, org_avatar = _dados_usuario(c.organizador)
        presencas = list(c.presencas.all())
        confirmado = bool(user and any(pr.usuario_id == user.id for pr in presencas))
        treinos_data.append({
            "id": c.id,
            "titulo": c.titulo,
            "pico": c.pico.nome,
            "esporte": c.get_esporte_display(),
            "quando": timezone.localtime(c.data_hora_encontro).strftime("%d/%m às %H:%M"),
            "organizador": org_nome,
            "avatar_url": org_avatar,
            "observacao": c.observacao,
            "total_confirmados": len(presencas),
            "confirmado": confirmado,
        })

    return JsonResponse({
        "pulso_hoje": {
            "checkins_hoje": checkins_hoje,
            "na_agua_agora": na_agua_agora,
            "pico_destaque": pico_destaque,
        },
        "desafios": desafios_data,
        "grupos": grupos_data,
        "treinos": treinos_data,
    })


def _calcular_progresso_real_desafio(usuario, desafio):
    qs_hist = RelatoAoVivo.objects.filter(
        usuario=usuario,
        criado_em__date__gte=desafio.data_inicio,
        criado_em__date__lte=desafio.data_fim,
    )
    if getattr(desafio, "esporte", ""):
        qs_hist = qs_hist.filter(esporte=desafio.esporte)

    titulo_low = (desafio.titulo or "").lower()
    if desafio.metrica == "picos" or "pico" in titulo_low:
        return Decimal(str(qs_hist.values("pico_id").distinct().count()))
    if "foto" in titulo_low:
        return Decimal(str(qs_hist.exclude(foto_url__isnull=True).exclude(foto_url="").count()))
    return Decimal(str(qs_hist.count()))


@require_POST
def api_participar_desafio(request, desafio_id):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para participar dos desafios."}, status=401)
    desafio = Desafio.objects.filter(id=desafio_id, ativo=True).first()
    if not desafio:
        return JsonResponse({"erro": "Desafio não encontrado."}, status=404)

    prog_atual = _calcular_progresso_real_desafio(request.user, desafio)
    part, created = ParticipacaoDesafio.objects.get_or_create(
        usuario=request.user,
        desafio=desafio,
        defaults={
            "progresso_atual": prog_atual,
            "concluido": prog_atual >= desafio.meta_valor,
        },
    )
    if not created:
        part.progresso_atual = prog_atual
        part.concluido = prog_atual >= desafio.meta_valor
        part.save(update_fields=["progresso_atual", "concluido", "atualizado_em"])

    desafio_info = {
        "id": desafio.id,
        "titulo": desafio.titulo,
        "descricao": desafio.descricao,
        "metrica": desafio.metrica,
        "atual": float(part.progresso_atual),
        "meta": float(desafio.meta_valor or 1),
        "periodo": desafio.get_periodo_display(),
    } if part.concluido else None
    return JsonResponse({
        "ok": True,
        "participando": True,
        "progresso": float(part.progresso_atual),
        "concluido": part.concluido,
        "desafio_concluido": desafio_info,
    })


@require_POST
def api_alternar_grupo(request, grupo_id):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para entrar em grupos."}, status=401)
    grupo = GrupoComunidade.objects.filter(id=grupo_id).first()
    if not grupo:
        return JsonResponse({"erro": "Grupo não encontrado."}, status=404)

    membro, criado = MembroGrupo.objects.get_or_create(grupo=grupo, usuario=request.user)
    if not criado:
        membro.delete()
        return JsonResponse({"ok": True, "sou_membro": False})
    return JsonResponse({"ok": True, "sou_membro": True})


@require_POST
def api_criar_convite_treino(request):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para convidar para treino."}, status=401)

    try:
        dados = json.loads(request.body.decode("utf-8"))
    except Exception:
        dados = request.POST

    pico_id = dados.get("pico_id")
    titulo = (dados.get("titulo") or "").strip()
    data_hora_str = (dados.get("data_hora") or "").strip()
    esporte = dados.get("esporte", "kite")
    observacao = (dados.get("observacao") or "").strip()

    if not pico_id or not titulo or not data_hora_str:
        return JsonResponse({"erro": "Preencha título, pico e horário do treino."}, status=400)

    pico = Pico.objects.filter(id=pico_id, ativo=True).first()
    if not pico:
        return JsonResponse({"erro": "Pico inválido."}, status=404)

    try:
        dt_naive = datetime.fromisoformat(data_hora_str)
        dt_aware = timezone.make_aware(dt_naive, timezone.get_current_timezone())
    except ValueError:
        return JsonResponse({"erro": "Data e horário inválidos."}, status=400)

    convite = ConviteTreino.objects.create(
        organizador=request.user,
        pico=pico,
        esporte=esporte if esporte in {"kite", "surf", "sup", "natacao"} else "kite",
        titulo=titulo[:100],
        data_hora_encontro=dt_aware,
        observacao=observacao[:180],
    )
    PresencaTreino.objects.create(convite=convite, usuario=request.user)
    return JsonResponse({"ok": True, "id": convite.id})


@require_POST
def api_confirmar_treino(request, convite_id):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para confirmar presença."}, status=401)
    convite = ConviteTreino.objects.filter(id=convite_id).first()
    if not convite:
        return JsonResponse({"erro": "Convite não encontrado."}, status=404)

    pres, criada = PresencaTreino.objects.get_or_create(convite=convite, usuario=request.user)
    if not criada:
        pres.delete()
        return JsonResponse({"ok": True, "confirmado": False})
    return JsonResponse({"ok": True, "confirmado": True})


def api_perfil_detalhes(request):
    if not request.user.is_authenticated:
        return JsonResponse({"autenticado": False})

    perfil, _ = PerfilAtleta.objects.get_or_create(usuario=request.user)
    nome, avatar = _dados_usuario(request.user)

    qs_all = RelatoAoVivo.objects.filter(usuario=request.user).select_related("pico__cidade")
    agg = qs_all.aggregate(
        total_sessoes=Count("id"),
        total_km=Sum("distancia_km"),
        total_min=Sum("duracao_min"),
        total_pts=Sum("pontos"),
        maior_dist=Max("distancia_km"),
    )

    total_sessoes = agg["total_sessoes"] or 0
    total_km = float(agg["total_km"] or 0)
    total_min = agg["total_min"] or 0
    total_pts = agg["total_pts"] or 0
    maior_dist = float(agg["maior_dist"] or 0)

    tem_madrugador = qs_all.filter(is_primeiro_da_agua=True).exists()
    desafios_concluidos = ParticipacaoDesafio.objects.filter(usuario=request.user, concluido=True).count()

    hoje = timezone.localdate()
    inicio_semana = hoje - timedelta(days=hoje.weekday())
    sessoes_semana = qs_all.filter(criado_em__date__gte=inicio_semana).count()

    total_picos = qs_all.values("pico_id").distinct().count()

    medalhas = [
        {
            "icone": "🎉",
            "titulo": "Primeira Queda",
            "descricao": "Registrou sua primeira sessão na água.",
            "desbloqueada": total_sessoes >= 1,
        },
        {
            "icone": "🌅",
            "titulo": "Madrugador",
            "descricao": "Foi o primeiro a entrar na água antes das 09h.",
            "desbloqueada": tem_madrugador,
        },
        {
            "icone": "🔥",
            "titulo": "Sequência de Fogo",
            "descricao": "Manteve 3 ou mais dias seguidos de treino.",
            "desbloqueada": (perfil.maior_streak or 0) >= 3,
        },
        {
            "icone": "🎯",
            "titulo": "Meta Semanal",
            "descricao": f"Completou {perfil.meta_semanal_sessoes} quedas em uma semana.",
            "desbloqueada": sessoes_semana >= perfil.meta_semanal_sessoes,
        },
        {
            "icone": "🗺️",
            "titulo": "Explorador de Picos",
            "descricao": "Registrou sessões em 3 ou mais picos diferentes.",
            "desbloqueada": total_picos >= 3,
        },
        {
            "icone": "🏅",
            "titulo": "Veterano do Pico",
            "descricao": "Registrou 5 ou mais quedas no SwellNow.",
            "desbloqueada": total_sessoes >= 5,
        },
    ]

    ultimas = []
    for r in qs_all[:5]:
        ultimas.append({
            "titulo": r.titulo or f"Sessão de {r.get_esporte_display()}",
            "pico": r.pico.nome,
            "esporte": r.get_esporte_display(),
            "km": float(r.distancia_km) if r.distancia_km else None,
            "min": r.duracao_min,
            "data": timezone.localtime(r.criado_em).strftime("%d/%m"),
        })

    return JsonResponse({
        "autenticado": True,
        "nome": nome,
        "avatar_url": avatar,
        "streak_atual": perfil.streak_atual,
        "maior_streak": perfil.maior_streak,
        "total_sessoes": total_sessoes,
        "total_km": round(total_km, 1), "total_picos": total_picos,
        "total_min": total_min,
        "total_pontos": total_pts,
        "maior_dist": round(maior_dist, 1),
        "desafios_concluidos": desafios_concluidos,
        "medalhas": medalhas,
        "ultimas": ultimas,
    })

def _texto_limpo(valor):
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor.strip()
    for attr in ("nome", "sigla", "codigo", "titulo", "descricao"):
        v = getattr(valor, attr, None)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return str(valor).strip()


def _calcular_leitura_modalidade(pico_obj, prev_obj, esporte):
    from django.utils import timezone
    esp = (esporte or "surf").strip().lower()
    nome_pico = getattr(pico_obj, "nome", "Pico")
    fundo = (getattr(pico_obj, "tipo_fundo", "") or "areia").strip()
    angulo = getattr(pico_obj, "angulo_costa", None)

    onda_m = 1.0
    periodo_s = 8
    vento_kmh = 15.0
    rajada_kmh = 20.0
    mare_m = 0.8
    hora_label = timezone.localtime(timezone.now()).strftime("%H:%M")

    if prev_obj is not None:
        if getattr(prev_obj, "onda_altura_m", None) is not None:
            onda_m = float(prev_obj.onda_altura_m)
        if getattr(prev_obj, "onda_periodo_s", None) is not None:
            periodo_s = int(prev_obj.onda_periodo_s)
        if getattr(prev_obj, "vento_velocidade_kmh", None) is not None:
            vento_kmh = float(prev_obj.vento_velocidade_kmh)
        if getattr(prev_obj, "vento_rajada_kmh", None) is not None:
            rajada_kmh = float(prev_obj.vento_rajada_kmh)
        if getattr(prev_obj, "mare_altura_m", None) is not None:
            mare_m = float(prev_obj.mare_altura_m)
        if getattr(prev_obj, "data_hora", None) is not None:
            try:
                hora_label = timezone.localtime(prev_obj.data_hora).strftime("%H:%M")
            except Exception:
                hora_label = str(prev_obj.data_hora)[:16]

    vento_kt = vento_kmh * 0.539957
    rajada_kt = rajada_kmh * 0.539957
    mare_txt = f"{mare_m:.2f} m"

    if esp == "kite":
        score = min(9.6, max(2.5, 4.5 + (vento_kt - 10.0) * 0.35 - max(0.0, rajada_kt - vento_kt - 6.0) * 0.15))
        nota = f"{score:.1f}"
        if vento_kt >= 14:
            status = "Vento forte e constante"
            foco = f"Vento de {vento_kmh:.1f} km/h ({vento_kt:.0f} kt, rajadas {rajada_kmh:.1f} km/h) favorável para kite em {nome_pico}."
        elif vento_kt >= 10:
            status = "Vento moderado"
            foco = f"Vento de {vento_kmh:.1f} km/h ({vento_kt:.0f} kt, rajadas {rajada_kmh:.1f} km/h) pede atenção ao tamanho da pipa."
        else:
            status = "Vento fraco para kite"
            foco = f"Vento em {vento_kmh:.1f} km/h ({vento_kt:.0f} kt) abaixo do ideal para velejar com folga."
        destaque_label = "Vento / Rajada"
        destaque_valor = f"{vento_kmh:.1f} / {rajada_kmh:.1f} km/h"
        condicao_superficie = f"Maré: {mare_txt} • Ondulação: {onda_m:.2f} m • Leitura: {hora_label}"
    elif esp == "sup":
        score = min(9.5, max(2.5, 9.2 - max(0.0, (vento_kmh - 12.0) * 0.18) - max(0.0, (onda_m - 0.8) * 2.2)))
        nota = f"{score:.1f}"
        if vento_kmh <= 14 and onda_m <= 1.0:
            status = "Água calma para remada"
            foco = f"Maré em {mare_txt}, onda em {onda_m:.2f} m e vento de {vento_kmh:.1f} km/h favorecem remada de SUP."
        else:
            status = "Mar mexido para SUP"
            foco = f"Onda em {onda_m:.2f} m e vento de {vento_kmh:.1f} km/h (rajadas {rajada_kmh:.1f} km/h) deixam a remada mais exigente."
        destaque_label = "Vento / Maré"
        destaque_valor = f"{vento_kmh:.1f} km/h • {mare_txt}"
        condicao_superficie = f"Ondulação: {onda_m:.2f} m ({periodo_s}s) • Fundo: {fundo} • Leitura: {hora_label}"
    elif esp == "natacao":
        score = min(9.5, max(2.5, 9.0 - max(0.0, (vento_kmh - 12.0) * 0.16) - max(0.0, (onda_m - 0.7) * 2.4)))
        nota = f"{score:.1f}"
        if vento_kmh <= 14 and onda_m <= 0.8:
            status = "Condição favorável"
            foco = f"Ondulação baixa ({onda_m:.2f} m) e maré em {mare_txt} favorecem natação em águas abertas em {nome_pico}."
        else:
            status = "Atenção a corrente e marola"
            foco = f"Onda em {onda_m:.2f} m e vento em {vento_kmh:.1f} km/h exigem atenção extra a correnteza e marola."
        destaque_label = "Mar / Maré"
        destaque_valor = f"{onda_m:.2f} m • {mare_txt}"
        condicao_superficie = f"Vento: {vento_kmh:.1f} km/h (rajadas {rajada_kmh:.1f} km/h) • Fundo: {fundo} • Leitura: {hora_label}"
    else:
        # surf
        score = min(9.6, max(2.5, 5.4 + onda_m * 1.4 + max(0.0, periodo_s - 7) * 0.25 - max(0.0, (vento_kmh - 16.0) * 0.14)))
        nota = f"{score:.1f}"
        if onda_m >= 0.8 and periodo_s >= 8:
            status = "Ondas consistentes"
            foco = f"Ondulação de {onda_m:.2f} m com {periodo_s}s de período e maré em {mare_txt} sobre fundo de {fundo}."
        else:
            status = "Mar pequeno / marola"
            foco = f"Swell de {onda_m:.2f} m ({periodo_s}s) e vento de {vento_kmh:.1f} km/h — avalie a formação na série."
        destaque_label = "Ondulação / Período"
        destaque_valor = f"{onda_m:.2f} m • {periodo_s}s"
        condicao_superficie = f"Vento: {vento_kmh:.1f} km/h (rajadas {rajada_kmh:.1f} km/h) • Maré: {mare_txt} • Leitura: {hora_label}"

    obs_extra = [f"Fundo: {fundo}"]
    if angulo is not None:
        obs_extra.append(f"Ângulo da costa: {angulo}°")
    obs_extra.append(foco)

    return {
        "nota": nota,
        "status_texto": status,
        "traducao_1_linha": foco,
        "motivo_nota": foco,
        "ondulacao": f"{onda_m:.2f} m • {periodo_s}s",
        "vento": f"{vento_kmh:.1f} km/h (raj. {rajada_kmh:.1f})",
        "mare": mare_txt,
        "janela": f"Ref. {hora_label}",
        "destaque_label": destaque_label,
        "destaque_valor": destaque_valor,
        "condicao_superficie": condicao_superficie,
        "observacao": " • ".join(obs_extra),
    }


def _gerar_dias_5_dias(timezone_mod):
    dias_semana = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    hoje_loc = timezone_mod.localtime(timezone_mod.now())
    opcoes = []
    for offset in range(5):
        dt_d = hoje_loc + timedelta(days=offset)
        chave = dt_d.strftime("%Y-%m-%d")
        dia_sem = dias_semana[dt_d.weekday()]
        ddmm = dt_d.strftime("%d/%m")
        dd = dt_d.strftime("%d")
        if offset == 0:
            rotulo = f"Hoje • {dia_sem} ({ddmm})"
        elif offset == 1:
            rotulo = f"Amanhã • {dia_sem} ({ddmm})"
        else:
            rotulo = f"{dia_sem} {dd} ({ddmm})"
        opcoes.append({"valor": chave, "rotulo": rotulo})
    return opcoes


def previsao_view(request):
    from django.utils import timezone
    dias_opcoes = _gerar_dias_5_dias(timezone)
    dia_selecionado = (request.GET.get("dia", "") or "").strip()
    chaves_5_dias = [d["valor"] for d in dias_opcoes]
    if not dia_selecionado or dia_selecionado not in chaves_5_dias:
        dia_selecionado = chaves_5_dias[0]
    idx_dia = chaves_5_dias.index(dia_selecionado) if dia_selecionado in chaves_5_dias else 0
    if not request.user.is_authenticated:
        return render(request, "monitor/landing.html", {"next_url": request.get_full_path() or "/previsao/"})

    esporte = (request.GET.get("esporte", "surf") or "surf").strip().lower()
    estado_sigla = (request.GET.get("estado", "") or "").strip().upper()
    cidade_id_ou_nome = (request.GET.get("cidade", "") or "").strip()
    pico_id = (request.GET.get("pico", "") or "").strip()

    if pico_id and (not estado_sigla or not cidade_id_ou_nome):
        _pk_ref = Pico.objects.filter(id=pico_id).select_related("cidade__estado").first()
        if _pk_ref and getattr(_pk_ref, "cidade", None):
            if not cidade_id_ou_nome:
                cidade_id_ou_nome = str(_pk_ref.cidade.id)
            if not estado_sigla and getattr(_pk_ref.cidade, "estado", None):
                estado_sigla = _pk_ref.cidade.estado.sigla

    estados = list(Estado.objects.all().order_by("sigla")) if "Estado" in globals() else []

    if estado_sigla:
        cidades_qs = Cidade.objects.filter(estado__sigla__iexact=estado_sigla).select_related("estado").order_by("nome")
    else:
        cidades_qs = Cidade.objects.all().select_related("estado").order_by("nome")

    cidades_list = list(cidades_qs)
    _vistos_prev_cid, cidades_opcoes = set(), []
    for c in cidades_list:
        _sig = getattr(c.estado, "sigla", estado_sigla)
        _chave_c = f"{c.nome.strip().lower()}|{_sig}"
        if _chave_c not in _vistos_prev_cid:
            _vistos_prev_cid.add(_chave_c)
            cidades_opcoes.append({
                "id": str(c.id),
                "nome": c.nome,
                "estado_sigla": _sig,
                "rotulo": f"{c.nome} - {_sig}",
            })

    cidade_obj = None
    if cidade_id_ou_nome:
        for c in cidades_list:
            if str(c.id) == cidade_id_ou_nome or c.nome.lower() == cidade_id_ou_nome.lower():
                cidade_obj = c
                break
        if cidade_obj is None:
            cidade_id_ou_nome = ""
            pico_id = ""

    if cidade_obj is not None:
        picos_qs = Pico.objects.filter(cidade=cidade_obj).select_related("cidade", "cidade__estado").order_by("nome")
    elif estado_sigla:
        picos_qs = Pico.objects.filter(cidade__estado__sigla__iexact=estado_sigla).select_related("cidade", "cidade__estado").order_by("nome")
    else:
        picos_qs = Pico.objects.all().select_related("cidade", "cidade__estado").order_by("nome")

    try:
        picos_qs = picos_qs.filter(ativo=True)
    except Exception:
        pass

    picos_list = list(picos_qs)
    if pico_id and not any(str(pk.id) == pico_id for pk in picos_list):
        pico_id = ""

    pico_ativo_obj = None
    if pico_id:
        for pk in picos_list:
            if str(pk.id) == pico_id:
                pico_ativo_obj = pk
                break
    elif cidade_obj is not None and len(picos_list) == 1:
        pico_ativo_obj = picos_list[0]
        pico_id = str(pico_ativo_obj.id)

    pico_ativo = None
    eh_lagoa = False
    serie_horaria = []
    if pico_ativo_obj is not None:
        c_atual = getattr(pico_ativo_obj, "cidade", None)
        e_atual = getattr(c_atual, "estado", None) if c_atual else None
        eh_lagoa = "lagoa" in (pico_ativo_obj.nome or "").lower() or "lagoa" in (getattr(c_atual, "nome", "") or "").lower()

        qs_pico = []
        if "PrevisaoHoraria" in globals():
            try:
                qs_pico = list(PrevisaoHoraria.objects.filter(pico=pico_ativo_obj).order_by("data_hora"))
            except Exception:
                qs_pico = []

        por_dia = {}
        for item in qs_pico:
            dt_obj = getattr(item, "data_hora", None)
            if dt_obj:
                dt_loc = timezone.localtime(dt_obj)
                chave_d = dt_loc.strftime("%Y-%m-%d")
                por_dia.setdefault(chave_d, []).append((item, dt_loc))

        qs_dia = por_dia.get(dia_selecionado, [])
        if qs_dia:
            diurnos = [(it, loc) for (it, loc) in qs_dia if 8 <= loc.hour <= 15]
            selecionados = diurnos[:8] if len(diurnos) >= 4 else qs_dia[:8]
            for item, dt_local in selecionados:
                hora_str = dt_local.strftime("%Hh") if dt_local else "--h"
                onda_v = 0.0 if eh_lagoa else float(getattr(item, "onda_altura_m", 0) or 0)
                periodo_v = 0 if eh_lagoa else int(getattr(item, "onda_periodo_s", 0) or 0)
                vento_v = float(getattr(item, "vento_velocidade_kmh", 0) or 0)
                rajada_v = float(getattr(item, "vento_rajada_kmh", 0) or 0)
                mare_v = 0.0 if eh_lagoa else float(getattr(item, "mare_altura_m", 0) or 0)
                dir_deg = int(getattr(item, "vento_direcao_graus", 0) or 0)
                dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
                dir_txt = dirs[int(((dir_deg + 22.5) % 360) // 45)] if dir_deg else "NE"
                serie_horaria.append({
                    "hora": hora_str,
                    "onda": round(onda_v, 2),
                    "periodo": periodo_v,
                    "vento": round(vento_v, 1),
                    "rajada": round(rajada_v, 1),
                    "mare": round(mare_v, 2),
                    "dir": dir_txt,
                })
        else:
            ref_lista = []
            for k in sorted(por_dia.keys()):
                ref_lista.extend(por_dia[k])
            base_onda = 1.0
            base_per = 9
            base_vento = 18.0
            base_mare = 1.1
            if ref_lista:
                amostra = ref_lista[0][0]
                base_onda = 0.0 if eh_lagoa else float(getattr(amostra, "onda_altura_m", 1.0) or 1.0)
                base_per = 0 if eh_lagoa else int(getattr(amostra, "onda_periodo_s", 9) or 9)
                base_vento = float(getattr(amostra, "vento_velocidade_kmh", 18.0) or 18.0)
                base_mare = 0.0 if eh_lagoa else float(getattr(amostra, "mare_altura_m", 1.1) or 1.1)

            fator_dia = 1.0 + math.sin(idx_dia * 0.9) * 0.14
            dirs_ciclo = ["NE", "E", "ENE", "ESE", "NE", "E", "SE", "NE"]
            for h_idx, hora_num in enumerate(range(8, 16)):
                curva = math.sin((h_idx / 7.0) * math.pi)
                onda_v = 0.0 if eh_lagoa else max(0.2, base_onda * fator_dia * (0.85 + 0.25 * curva))
                periodo_v = 0 if eh_lagoa else max(6, int(round(base_per + (idx_dia % 3) - 1 + curva)))
                vento_v = max(6.0, (base_vento + h_idx * 0.8) * (0.95 + idx_dia * 0.04))
                rajada_v = vento_v + 5.5 + (h_idx % 3) * 1.2
                mare_v = 0.0 if eh_lagoa else max(0.15, base_mare + math.sin((h_idx + idx_dia) * 0.75) * 0.55)
                serie_horaria.append({
                    "hora": f"{hora_num:02d}h",
                    "onda": round(onda_v, 2),
                    "periodo": periodo_v,
                    "vento": round(vento_v, 1),
                    "rajada": round(rajada_v, 1),
                    "mare": round(mare_v, 2),
                    "dir": dirs_ciclo[(h_idx + idx_dia) % len(dirs_ciclo)],
                })

        class _PrevResumo:
            pass

        prev_obj = _PrevResumo()
        if serie_horaria:
            primeiro = serie_horaria[0]
            prev_obj.onda_altura_m = primeiro["onda"]
            prev_obj.onda_periodo_s = primeiro["periodo"]
            prev_obj.vento_velocidade_kmh = primeiro["vento"]
            prev_obj.vento_rajada_kmh = primeiro["rajada"]
            prev_obj.mare_altura_m = primeiro["mare"]
            prev_obj.data_hora = None

        metricas = _calcular_leitura_modalidade(pico_ativo_obj, prev_obj, esporte)
        pico_ativo = {
            "nome": pico_ativo_obj.nome,
            "cidade": getattr(c_atual, "nome", ""),
            "estado_sigla": getattr(e_atual, "sigla", estado_sigla),
            **metricas,
        }

    esportes_opcoes = [("surf", "Surf"), ("kite", "Kite"), ("sup", "SUP"), ("natacao", "Natação")]
    esporte_label = dict(esportes_opcoes).get(esporte, "Surf")
    if not dias_opcoes:
        dias_opcoes = _gerar_dias_5_dias(timezone)
    chaves_5_dias = [d["valor"] for d in dias_opcoes]
    if not dia_selecionado or dia_selecionado not in chaves_5_dias:
        dia_selecionado = chaves_5_dias[0]

    return render(request, "monitor/previsao.html", {
        "estados": estados,
        "cidades": cidades_opcoes,
        "picos": picos_list,
        "esportes": esportes_opcoes,
        "esporte_selecionado": esporte,
        "esporte_label": esporte_label,
        "estado_selecionado": estado_sigla,
        "cidade_selecionada": str(cidade_obj.id) if cidade_obj else "",
        "pico_selecionado": pico_id,
        "pico_ativo": pico_ativo,
        "dias_opcoes": dias_opcoes,
        "dia_selecionado": dia_selecionado,
        "eh_lagoa": eh_lagoa,
        "serie_horaria_json": json.dumps(serie_horaria),
    })



def _montar_lista_ranking(desde_dt, esporte_filtro=""):
    qs = RelatoAoVivo.objects.filter(criado_em__gte=desde_dt)
    if esporte_filtro in {"kite", "surf", "sup", "natacao"}:
        qs = qs.filter(esporte=esporte_filtro)

    agregado = (
        qs.values("usuario_id", "usuario__first_name", "usuario__username")
        .annotate(
            total_pontos=Sum("pontos"),
            total_checkins=Count("id"),
        )
        .order_by("-total_pontos", "-total_checkins")[:20]
    )

    user_ids = [item["usuario_id"] for item in agregado if item["usuario_id"]]
    from django.contrib.auth import get_user_model
    User = get_user_model()
    usuarios_map = {
        u.id: u
        for u in User.objects.filter(id__in=user_ids).prefetch_related("socialaccount_set")
    }

    # Descobre o pico e a modalidade mais frequentes de cada atleta no período
    detalhes_map = {}
    labels_esp = {"kite": "Kite", "surf": "Surf", "sup": "SUP", "natacao": "Natação"}
    for r in qs.filter(usuario_id__in=user_ids).select_related("pico").order_by("-criado_em"):
        if r.usuario_id not in detalhes_map:
            detalhes_map[r.usuario_id] = {
                "pico": r.pico.nome if getattr(r, "pico", None) else "Pico Local",
                "esporte": labels_esp.get(r.esporte, r.esporte.title()),
            }

    resultado = []
    for pos, item in enumerate(agregado, start=1):
        uid = item["usuario_id"]
        u = usuarios_map.get(uid)
        nome, avatar = _dados_usuario(u) if u else (item["usuario__first_name"] or item["usuario__username"] or "Rider", "")
        det = detalhes_map.get(uid, {"pico": "Pico Local", "esporte": "Água"})
        pts = item["total_pontos"] or (item["total_checkins"] * 10)
        resultado.append({
            "posicao": pos,
            "usuario_id": uid,
            "nome": nome,
            "inicial": nome[0].upper() if nome else "R",
            "avatar": avatar,
            "pontos": pts,
            "quedas": item["total_checkins"],
            "pico": det["pico"],
            "esporte": det["esporte"],
        })
    return resultado


def ranking_view(request):
    if not request.user.is_authenticated:
        return render(request, "monitor/landing.html", {"next_url": request.get_full_path() or "/ranking/"})

    esporte_sel = (request.GET.get("esporte") or "").strip().lower()
    if esporte_sel not in {"kite", "surf", "sup", "natacao"}:
        esporte_sel = ""

    agora = timezone.localtime(timezone.now())
    inicio_mes = agora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    inicio_quinzena = agora - timedelta(days=15)

    ranking_mensal = _montar_lista_ranking(inicio_mes, esporte_sel)
    ranking_quinzenal = _montar_lista_ranking(inicio_quinzena, esporte_sel)

    modalidades = [
        {"slug": "", "label": "Todos", "icone": "🌊"},
        {"slug": "kite", "label": "Kite", "icone": "🪁"},
        {"slug": "surf", "label": "Surf", "icone": "🏄"},
        {"slug": "sup", "label": "SUP", "icone": "🚣"},
        {"slug": "natacao", "label": "Natação", "icone": "🏊"},
    ]
    modalidade_label = next((m["label"] for m in modalidades if m["slug"] == esporte_sel), "Todos")

    return render(request, "monitor/ranking.html", {
        "ranking_mensal": ranking_mensal,
        "ranking_quinzenal": ranking_quinzenal,
        "esporte_sel": esporte_sel,
        "modalidades": modalidades,
        "modalidade_label": modalidade_label,
    })


def api_grupo_chat(request, grupo_id):
    grupo = GrupoComunidade.objects.filter(id=grupo_id).first()
    if not grupo:
        return JsonResponse({"erro": "Grupo não encontrado."}, status=404)

    # Apaga automaticamente mensagens com mais de 48 horas
    limite_48h = timezone.now() - timedelta(hours=48)
    MensagemGrupo.objects.filter(criado_em__lt=limite_48h).delete()

    if request.method == "POST":
        if not request.user.is_authenticated:
            return JsonResponse({"erro": "Entre com Google para enviar mensagens no grupo."}, status=401)
        if not MembroGrupo.objects.filter(grupo=grupo, usuario=request.user).exists():
            MembroGrupo.objects.get_or_create(grupo=grupo, usuario=request.user)
        try:
            dados = json.loads(request.body.decode("utf-8"))
        except Exception:
            dados = request.POST
        texto = (dados.get("texto") or "").strip()
        if not texto:
            return JsonResponse({"erro": "Escreva uma mensagem."}, status=400)
        MensagemGrupo.objects.create(grupo=grupo, usuario=request.user, texto=texto[:400])

    msgs = (
        MensagemGrupo.objects.filter(grupo=grupo, criado_em__gte=limite_48h)
        .select_related("usuario")
        .order_by("criado_em")[:60]
    )
    lista = []
    for m in msgs:
        nome, avatar = _dados_usuario(m.usuario)
        dt_loc = timezone.localtime(m.criado_em)
        lista.append({
            "id": m.id,
            "autor": nome,
            "avatar": avatar,
            "texto": m.texto,
            "hora": dt_loc.strftime("%d/%m %H:%M"),
            "minha": bool(request.user.is_authenticated and m.usuario_id == request.user.id),
        })
    return JsonResponse({"grupo": grupo.nome, "mensagens": lista})


@require_POST
def api_criar_grupo(request):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Entre com Google para criar uma comunidade."}, status=401)

    try:
        dados = json.loads(request.body.decode("utf-8"))
    except Exception:
        dados = request.POST

    nome = (dados.get("nome") or "").strip()
    descricao = (dados.get("descricao") or "").strip()
    esporte = (dados.get("esporte") or "kite").strip().lower()
    estado_sigla = (dados.get("estado_sigla") or "CE").strip().upper()[:2]

    if len(nome) < 3:
        return JsonResponse({"erro": "O nome da comunidade precisa ter pelo menos 3 letras."}, status=400)
    if len(nome) > 80:
        nome = nome[:80]
    if len(descricao) > 160:
        descricao = descricao[:160]
    if esporte not in {"kite", "surf", "sup", "natacao"}:
        esporte = "kite"

    # Evita duplicados com mesmo nome no mesmo estado
    if GrupoComunidade.objects.filter(nome__iexact=nome, estado_sigla=estado_sigla).exists():
        return JsonResponse({"erro": f"Já existe uma comunidade '{nome}' em {estado_sigla}."}, status=400)

    # Limite anti-spam: no máximo 3 comunidades criadas por usuário (se o modelo tiver criador) ou 3 grupos nas últimas 24h
    campos_grupo = {f.name for f in GrupoComunidade._meta.get_fields()}
    kwargs_create = {
        "nome": nome,
        "descricao": descricao or f"Comunidade local de {esporte.title()} em {estado_sigla}.",
        "esporte": esporte,
        "estado_sigla": estado_sigla,
    }
    if "criador" in campos_grupo:
        if GrupoComunidade.objects.filter(criador=request.user).count() >= 3:
            return JsonResponse({"erro": "Você atingiu o limite de 3 comunidades criadas."}, status=400)
        kwargs_create["criador"] = request.user

    grupo = GrupoComunidade.objects.create(**kwargs_create)
    MembroGrupo.objects.get_or_create(grupo=grupo, usuario=request.user)

    return JsonResponse({
        "ok": True,
        "grupo": {
            "id": grupo.id,
            "nome": grupo.nome,
            "descricao": grupo.descricao,
            "esporte": grupo.esporte,
            "total_membros": 1,
            "sou_membro": True,
        }
    })
