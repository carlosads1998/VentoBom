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

def dashboard(request):
    esporte = request.GET.get("esporte", "kite")
    estado_sigla = request.GET.get("estado", "CE")
    cidade_slug = request.GET.get("cidade", "")
    busca = request.GET.get("q", "").strip()
    try:
        dia_offset = max(0, min(6, int(request.GET.get("dia", 0))))
    except ValueError:
        dia_offset = 0

    estados = Estado.objects.all()
    estado_atual = estados.filter(sigla=estado_sigla).first() or estados.first()
    cidades = Cidade.objects.filter(estado=estado_atual) if estado_atual else Cidade.objects.none()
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
            is_lagoa = any(k in pico.nome.lower() for k in ["lagoa", "ilha do guajiru", "foz", "barra grande"])
            lista_dia = prevs_por_pico_dia.get((pico.id, data_alvo), [])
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
                avaliacao = calcular_score(prev_atual, esporte, pico.angulo_costa, is_lagoa=is_lagoa)
                onda_atual = float(prev_atual.onda_altura_m or 0)
                periodo_atual = prev_atual.onda_periodo_s or 0
                potencia_atual = calcular_potencia_kw(onda_atual, periodo_atual)
                mare_atual = float(prev_atual.mare_altura_m or 0)

                labels, ondas_lista, vento_lista, rajada_lista, potencia_lista, mare_lista, pontos_horarios = [], [], [], [], [], [], []
                melhor_idx = 0
                melhor_score_hora = -1.0

                for idx_h, p in enumerate(serie):
                    h_str = timezone.localtime(p.data_hora).strftime("%Hh")
                    alt = float(p.onda_altura_m or 0)
                    per = p.onda_periodo_s or 0
                    pot = calcular_potencia_kw(alt, per)
                    mar = float(p.mare_altura_m or 0)
                    v_kmh = float(p.vento_velocidade_kmh or 0)
                    r_kmh = float(p.vento_rajada_kmh or 0)
                    av_h = calcular_score(p, esporte, pico.angulo_costa, is_lagoa=is_lagoa)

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
                        "onda_bussola": graus_para_bussola(p.onda_direcao_graus),
                        "vento": v_kmh,
                        "rajada": r_kmh,
                        "potencia": pot,
                        "mare": mar,
                    })

                if pontos_horarios:
                    pontos_horarios[melhor_idx]["is_melhor"] = True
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
                        av_d = calcular_score(p_ref, esporte, pico.angulo_costa, is_lagoa=is_lagoa)
                        resumo_semana.append({
                            "rotulo": d_info["rotulo"],
                            "data_curta": d_info["data_curta"],
                            "onda": float(p_ref.onda_altura_m or 0),
                            "vento": float(p_ref.vento_velocidade_kmh or 0),
                            "score": av_d["score"],
                            "badge_hex": av_d["badge_hex"],
                        })

                ranking.append({
                    "id": pico.id,
                    "nome": pico.nome,
                    "cidade": f"{pico.cidade.nome}, {pico.cidade.estado.sigla}",
                    "score": avaliacao["score"],
                    "selo_hero": avaliacao["selo_hero"],
                    "badge_hex": avaliacao["badge_hex"],
                    "traducao_1_linha": avaliacao["traducao_1_linha"],
                    "equipamento_curto": avaliacao["equipamento_curto"],
                    "alerta_hero": avaliacao["alerta_hero"],
                    "melhor_horario_texto": melhor_horario_texto,
                    "melhor_idx": melhor_idx,
                    "onda_atual": onda_atual,
                    "onda_bussola": graus_para_bussola(prev_atual.onda_direcao_graus),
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
    top5 = ranking[:5]

    if top5:
        for i, d_nav in enumerate(dias_navegacao):
            d_nav["badge_hex"] = top5[0]["resumo_semana"][i]["badge_hex"] if i < len(top5[0]["resumo_semana"]) else "#7F8C8D"

    return render(request, "monitor/dashboard.html", {
        "esporte": esporte,
        "estados": estados,
        "estado_atual": estado_atual,
        "cidades": cidades,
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


def _serializar_relato(r):
    nome = (r.usuario.first_name or r.usuario.username.split("@")[0]).strip().title()
    foto_url = ""
    if hasattr(r.usuario, "socialaccount_set"):
        sa = r.usuario.socialaccount_set.filter(provider="google").first()
        if sa and isinstance(sa.extra_data, dict):
            foto_url = sa.extra_data.get("picture", "")
    return {
        "id": r.id,
        "autor": nome,
        "inicial": nome[0].upper() if nome else "P",
        "foto_url": foto_url,
        "status_label": r.get_status_display(),
        "status_code": r.status,
        "tempo": f"há {timesince(r.criado_em).split(',')[0]}",
        "texto": r.texto,
        "pico_nome": r.pico.nome,
    }


def api_relatos(request):
    pico_id = request.GET.get("pico_id")
    limite = timezone.now() - timedelta(hours=6)
    qs = RelatoAoVivo.objects.filter(criado_em__gte=limite).select_related("usuario", "pico")
    if pico_id:
        qs = qs.filter(pico_id=pico_id)
    return JsonResponse({"relatos": [_serializar_relato(r) for r in qs[:15]]})


@require_POST
def api_criar_relato(request):
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Faça login com Google para publicar."}, status=401)
    try:
        dados = json.loads(request.body.decode("utf-8"))
    except Exception:
        dados = request.POST
    pico_id = dados.get("pico_id")
    status = dados.get("status", "na_agua")
    texto = (dados.get("texto") or "").strip()
    if not pico_id or not texto:
        return JsonResponse({"erro": "Selecione o pico e escreva como está o mar."}, status=400)
    if status not in {"na_agua", "na_areia", "chegando"}:
        status = "na_agua"
    pico = Pico.objects.filter(id=pico_id, ativo=True).first()
    if not pico:
        return JsonResponse({"erro": "Praia/lagoa inválida."}, status=404)
    relato = RelatoAoVivo.objects.create(
        usuario=request.user,
        pico=pico,
        status=status,
        texto=texto[:240],
    )
    return JsonResponse({"ok": True, "relato": _serializar_relato(relato)})
