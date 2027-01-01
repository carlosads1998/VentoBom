import hmac
import io
import json
import logging
import math
import os
import threading
import time
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db.models import Count, Sum
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.http import require_GET

from monitor.forms import AnuncioTripForm, PerfilUsuarioForm
from monitor.models import (
    AnuncioTrip,
    CheckIn,
    Cidade,
    ConclusaoTarefa,
    Estado,
    PerfilUsuario,
    Pico,
    PontuacaoEvento,
    PostagemMural,
    PresencaMural,
    ReacaoCheckIn,
    Tarefa,
)
from monitor.services.consulta import modalidades_disponiveis_para_pico, obter_pacote_previsao

logger = logging.getLogger(__name__)

_CRON_LOCK = threading.Lock()
_CRON_CACHE_KEY = "swellnow_cron_atualizar_previsoes_ativo"
_CRON_CACHE_TTL_S = 1800  # 30 minutos de segurança caso um worker reinicie

JANELAS_VALIDAS = ("24h", "48h", "7d")
JANELA_PADRAO = "24h"
DIAS_ATUALIZACAO_PADRAO = 5
SITE_BASE_URL = "https://swellnow.com.br"


def _liberar_lock_cron() -> None:
    try:
        cache.delete(_CRON_CACHE_KEY)
    except Exception:
        logger.exception("Erro ao liberar chave de lock do cron no cache")


def _resolver_janela(request) -> str:
    janela_raw = (request.GET.get("janela") or request.POST.get("janela") or "").strip().lower()
    if janela_raw in JANELAS_VALIDAS:
        return janela_raw
    return JANELA_PADRAO


def _montar_query_navegacao(
    pico_id=None,
    modalidade: str = "",
    janela: str = "",
    aba: str = "",
) -> str:
    params = {}
    if pico_id:
        params["pico"] = pico_id
    if modalidade:
        params["modalidade"] = modalidade
    if janela in JANELAS_VALIDAS:
        params["janela"] = janela
    if aba in ("bora", "trips"):
        params["aba"] = aba
    return urlencode(params)


def _montar_query_filtros(modalidade: str = "", janela: str = "") -> str:
    params = {}
    if modalidade:
        params["modalidade"] = modalidade
    if janela in JANELAS_VALIDAS:
        params["janela"] = janela
    return urlencode(params)


def _nome_publico_usuario(usuario) -> str:
    if not usuario:
        return "Comunidade"
    perfil = getattr(usuario, "perfil", None)
    if perfil:
        return perfil.nome_publico
    return (usuario.get_full_name() or usuario.username or "Comunidade").strip()


def _avatar_url_usuario(usuario) -> str:
    if not usuario:
        return ""
    perfil = getattr(usuario, "perfil", None)
    if perfil and perfil.foto:
        return perfil.foto.url
    return ""


def _executar_atualizacao_em_background(
    dias: int = DIAS_ATUALIZACAO_PADRAO,
    ambiente: str | None = None,
    pico_id: int | None = None,
    sem_cache: bool = False,
):
    saida = io.StringIO()
    erros = io.StringIO()
    inicio = time.monotonic()
    try:
        kwargs = {
            "dias": dias,
            "sem_cache": sem_cache,
            "stdout": saida,
            "stderr": erros,
        }
        if ambiente:
            kwargs["ambiente"] = ambiente
        if pico_id is not None:
            kwargs["pico_id"] = pico_id
        logger.warning(
            "Iniciando atualizar_previsoes em background: dias=%s ambiente=%s pico_id=%s sem_cache=%s",
            dias,
            ambiente,
            pico_id,
            sem_cache,
        )
        call_command("atualizar_previsoes", **kwargs)
        texto_out = saida.getvalue().strip()
        texto_err = erros.getvalue().strip()
        if texto_out:
            logger.warning("Saida atualizar_previsoes: %s", texto_out)
        if texto_err:
            logger.warning("Avisos/erros atualizar_previsoes: %s", texto_err)
        duracao = time.monotonic() - inicio
        logger.warning(
            "Finalizado atualizar_previsoes em background em %.1fs: dias=%s ambiente=%s pico_id=%s sem_cache=%s",
            duracao,
            dias,
            ambiente,
            pico_id,
            sem_cache,
        )
    except Exception:
        logger.exception(
            "Erro fatal ao executar atualizar_previsoes em background: dias=%s ambiente=%s pico_id=%s sem_cache=%s",
            dias,
            ambiente,
            pico_id,
            sem_cache,
        )
    finally:
        saida.close()
        erros.close()
        with _CRON_LOCK:
            _liberar_lock_cron()


def _resolver_pico_e_modalidade(request, picos=None):
    if picos is None:
        picos = list(Pico.objects.select_related("cidade", "cidade__estado").order_by("nome"))
    pico_id_raw = (request.GET.get("pico") or request.POST.get("pico") or "").strip()

    pico_selecionado = None
    if pico_id_raw:
        pico_selecionado = next((p for p in picos if str(p.id) == pico_id_raw), None)

    if pico_selecionado is None and picos:
        pico_selecionado = next((p for p in picos if "titanzinho" in p.nome.lower()), picos[0])

    disponiveis = modalidades_disponiveis_para_pico(pico_selecionado) if pico_selecionado else ["surf"]
    modalidade_raw = (request.GET.get("modalidade") or request.POST.get("modalidade") or "").strip()
    modalidade_ativa = modalidade_raw if modalidade_raw in disponiveis else disponiveis[0]

    return picos, pico_selecionado, modalidade_ativa


def _render_bloqueio_comunidade(request, area_ativa: str):
    return render(
        request,
        "monitor/login_comunidade.html",
        {
            "area_ativa": area_ativa,
            "next_url": request.get_full_path(),
            "pico_id": (request.GET.get("pico") or request.POST.get("pico") or "").strip(),
            "modalidade_ativa": (
                request.GET.get("modalidade") or request.POST.get("modalidade") or ""
            ).strip(),
            "janela_ativa": _resolver_janela(request),
        },
    )


def _metricas_engajamento_usuario(usuario) -> tuple[int, int, int]:
    total_checkins = CheckIn.objects.filter(usuario=usuario).count()
    picos_visitados = CheckIn.objects.filter(usuario=usuario).values("pico_id").distinct().count()
    total_mural = (
        PostagemMural.objects.filter(autor=usuario).count()
        + PresencaMural.objects.filter(usuario=usuario).count()
    )
    return total_checkins, picos_visitados, total_mural


def _avaliar_e_concluir_tarefas(usuario, metricas: tuple[int, int, int] | None = None):
    if not usuario:
        return

    total_checkins, picos_visitados, total_mural = metricas or _metricas_engajamento_usuario(usuario)

    concluidas_ids = set(
        ConclusaoTarefa.objects.filter(usuario=usuario).values_list("tarefa_id", flat=True)
    )

    for tarefa in Tarefa.objects.filter(ativo=True):
        if tarefa.id in concluidas_ids:
            continue

        progresso = 0
        if tarefa.categoria == "FREQUENCIA":
            progresso = total_checkins
        elif tarefa.categoria == "EXPLORACAO":
            progresso = picos_visitados
        elif tarefa.categoria == "ENGAJAMENTO":
            progresso = total_mural

        if progresso >= max(1, tarefa.meta_requisito):
            _, criada = ConclusaoTarefa.objects.get_or_create(usuario=usuario, tarefa=tarefa)
            if criada:
                PontuacaoEvento.objects.create(
                    usuario=usuario,
                    tipo_evento="TAREFA",
                    pontos=tarefa.pontos_recompensa,
                    data_referencia=timezone.localdate(),
                )


def _ler_campo_pacote(obj, *nomes):
    if not obj:
        return None
    if isinstance(obj, dict):
        for nome in nomes:
            if nome in obj and obj[nome] not in (None, ""):
                return obj[nome]
        return None
    for nome in nomes:
        valor = getattr(obj, nome, None)
        if valor not in (None, ""):
            return valor
    return None


def _extrair_resumo_pacote_seo(pico, cidade_nome: str, estado_sigla: str, pacote) -> str:
    fallback = (
        f"Acompanhe vento, rajadas, swell e maré em {pico.nome} "
        f"({cidade_nome}/{estado_sigla}) no SwellNow."
    )
    if not pacote:
        return fallback

    atual = _ler_campo_pacote(pacote, "atual") or pacote
    resumo = _ler_campo_pacote(pacote, "resumo") or atual
    partes = []

    altura_onda = (
        _ler_campo_pacote(atual, "ondulacao_principal_m", "onda_total_m", "swell_m")
        or _ler_campo_pacote(resumo, "altura_onda_m", "onda_m", "altura_m")
    )
    periodo = (
        _ler_campo_pacote(atual, "ondulacao_principal_s", "onda_total_s", "swell_s")
        or _ler_campo_pacote(resumo, "periodo_s", "periodo")
    )
    vento_kt = _ler_campo_pacote(atual, "vento_kt") or _ler_campo_pacote(resumo, "vento_kt", "vento_nos")
    vento_kmh = _ler_campo_pacote(atual, "vento_kmh") or _ler_campo_pacote(resumo, "vento_kmh")
    mare = _ler_campo_pacote(atual, "mare_tendencia") or _ler_campo_pacote(resumo, "mare_status", "mare")

    if altura_onda is not None:
        txt_onda = f"ondas de {altura_onda} m"
        if periodo is not None:
            txt_onda += f" ({periodo} s)"
        partes.append(txt_onda)

    if vento_kt is not None or vento_kmh is not None:
        if vento_kt is not None and vento_kmh is not None:
            partes.append(f"vento de {vento_kt} kt ({vento_kmh} km/h)")
        elif vento_kt is not None:
            partes.append(f"vento de {vento_kt} kt")
        else:
            partes.append(f"vento de {vento_kmh} km/h")

    if mare:
        partes.append(f"maré {mare}")

    if not partes:
        return fallback

    return (
        f"Em {pico.nome} ({cidade_nome}/{estado_sigla}), a leitura atual aponta "
        + ", ".join(partes)
        + "."
    )


def _montar_json_ld_pico(
    pico, cidade_nome: str, estado_sigla: str, canonical_url: str, description: str
) -> str:
    breadcrumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "name": "SwellNow",
                "item": f"{SITE_BASE_URL}/",
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": pico.nome,
                "item": canonical_url,
            },
        ],
    }

    place = {
        "@type": "Place",
        "name": pico.nome,
        "description": description,
        "url": canonical_url,
        "address": {
            "@type": "PostalAddress",
            "addressLocality": cidade_nome,
            "addressRegion": estado_sigla,
            "addressCountry": "BR",
        },
    }

    lat = getattr(pico, "latitude", None)
    lng = getattr(pico, "longitude", None)
    if lat is not None and lng is not None:
        try:
            place["geo"] = {
                "@type": "GeoCoordinates",
                "latitude": float(lat),
                "longitude": float(lng),
            }
        except (TypeError, ValueError):
            pass

    payload = {
        "@context": "https://schema.org",
        "@graph": [breadcrumbs, place],
    }
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def _distancia_pico_km(origem, destino) -> float:
    lat1 = getattr(origem, "latitude", None)
    lon1 = getattr(origem, "longitude", None)
    lat2 = getattr(destino, "latitude", None)
    lon2 = getattr(destino, "longitude", None)
    if None in (lat1, lon1, lat2, lon2):
        return float("inf")
    try:
        r = 6371.0
        p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
        dlat = math.radians(float(lat2) - float(lat1))
        dlon = math.radians(float(lon2) - float(lon1))
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
        )
        return 2.0 * r * math.asin(math.sqrt(a))
    except (TypeError, ValueError):
        return float("inf")


def _ordenar_picos_proximos(pico_atual, candidatos, limite: int = 6):
    com_coord = [p for p in candidatos if _distancia_pico_km(pico_atual, p) < float("inf")]
    if com_coord:
        ordenados = sorted(
            com_coord,
            key=lambda p: (
                _distancia_pico_km(pico_atual, p),
                0 if getattr(p, "ambiente", None) == getattr(pico_atual, "ambiente", None) else 1,
                p.nome.lower(),
            ),
        )
        return ordenados[:limite]

    estado_id = (
        pico_atual.cidade.estado_id
        if (pico_atual.cidade and pico_atual.cidade.estado_id)
        else None
    )
    mesmo_estado = (
        [p for p in candidatos if p.cidade and p.cidade.estado_id == estado_id]
        if estado_id is not None
        else []
    )
    return (mesmo_estado or candidatos)[:limite]


def _montar_contexto_previsao(request, pico_selecionado, picos=None):
    if picos is None:
        picos = list(Pico.objects.select_related("cidade", "cidade__estado").order_by("nome"))

    disponiveis = modalidades_disponiveis_para_pico(pico_selecionado) if pico_selecionado else ["surf"]
    modalidade_raw = (request.GET.get("modalidade") or "").strip()
    modalidade_ativa = (
        modalidade_raw
        if modalidade_raw in disponiveis
        else (disponiveis[0] if pico_selecionado else "")
    )

    janela_ativa = _resolver_janela(request)
    pacote = (
        obter_pacote_previsao(pico_selecionado, modalidade_ativa)
        if (pico_selecionado and modalidade_ativa)
        else None
    )

    checkins_recentes = (
        list(
            CheckIn.objects.filter(pico=pico_selecionado)
            .select_related("usuario", "usuario__perfil")
            .order_by("-criado_em")[:4]
        )
        if pico_selecionado
        else []
    )

    picos_relacionados = []
    seo_resumo_pico = ""
    seo_json_ld = ""

    if pico_selecionado and pico_selecionado.slug:
        cidade_nome = pico_selecionado.cidade.nome if pico_selecionado.cidade else "Ceará"
        estado_sigla = (
            pico_selecionado.cidade.estado.sigla
            if (pico_selecionado.cidade and pico_selecionado.cidade.estado)
            else "CE"
        )
        if (pico_selecionado.ambiente or "").upper() == "LAGOA":
            seo_title = f"Previsão de vento na {pico_selecionado.nome} hoje | SwellNow"
            seo_description = (
                f"Previsão de vento hoje na {pico_selecionado.nome} ({cidade_nome}/{estado_sigla}). "
                "Velocidade em nós, rajadas e direção para kitesurf e wing foil no SwellNow."
            )
        else:
            seo_title = f"Previsão de ondas na {pico_selecionado.nome} hoje | SwellNow"
            seo_description = (
                f"Previsão de ondas e vento hoje na {pico_selecionado.nome} ({cidade_nome}/{estado_sigla}). "
                "Altura do swell, período e maré para surfe no SwellNow."
            )
        canonical_url = f"{SITE_BASE_URL}{pico_selecionado.get_absolute_url()}"

        relacionados_qs = [p for p in picos if p.id != pico_selecionado.id and p.slug]
        picos_relacionados = _ordenar_picos_proximos(pico_selecionado, relacionados_qs, limite=6)

        seo_resumo_pico = _extrair_resumo_pacote_seo(
            pico_selecionado, cidade_nome, estado_sigla, pacote
        )
        seo_json_ld = _montar_json_ld_pico(
            pico_selecionado, cidade_nome, estado_sigla, canonical_url, seo_description
        )
    else:
        seo_title = "SwellNow — Previsão de ondas e vento no Nordeste"
        seo_description = (
            "Previsão de ondas e vento para 500 picos de mar e lagoas nos 9 estados do Nordeste. "
            "Acompanhe swell, rajadas e condições de hoje para surfe e kitesurf."
        )
        canonical_url = f"{SITE_BASE_URL}/"

    return {
        "picos": [pico_selecionado] if pico_selecionado else [],
        "total_picos": len(picos),
        "pacote": pacote,
        "pico_selecionado": pico_selecionado,
        "pico": pico_selecionado,
        "modalidade_ativa": modalidade_ativa,
        "janela_ativa": janela_ativa,
        "checkins_recentes": checkins_recentes,
        "query_nav": _montar_query_navegacao(
            pico_id=pico_selecionado.id if pico_selecionado else None,
            modalidade=modalidade_ativa,
            janela=janela_ativa,
        ),
        "seo_title": seo_title,
        "seo_description": seo_description,
        "canonical_url": canonical_url,
        "seo_resumo_pico": seo_resumo_pico,
        "seo_json_ld": seo_json_ld,
        "picos_relacionados": picos_relacionados,
    }


@never_cache
def logout_view(request):
    if request.method == "POST":
        logout(request)
        request.session.flush()
    pico_id = (request.POST.get("pico") or request.GET.get("pico") or "").strip()
    modalidade = (request.POST.get("modalidade") or request.GET.get("modalidade") or "").strip()
    janela = _resolver_janela(request)
    query = _montar_query_navegacao(pico_id=pico_id, modalidade=modalidade, janela=janela)
    destino = reverse("monitor:previsao")
    return redirect(f"{destino}?{query}" if query else destino)


@login_required
@never_cache
def editar_perfil(request):
    perfil, _ = PerfilUsuario.objects.get_or_create(usuario=request.user)
    if request.method == "POST":
        form = PerfilUsuarioForm(request.POST, request.FILES, instance=perfil)
        if form.is_valid():
            form.save()
            messages.success(request, "Perfil atualizado com sucesso!")
            return redirect("monitor:feed")
    else:
        form = PerfilUsuarioForm(instance=perfil)

    return render(
        request,
        "monitor/perfil.html",
        {
            "form": form,
            "perfil": perfil,
        },
    )


@login_required
@never_cache
def historico_checkins(request):
    checkins = list(
        CheckIn.objects.filter(usuario=request.user)
        .select_related("pico", "pico__cidade", "pico__cidade__estado")
        .order_by("-data_hora_sessao", "-criado_em")
    )
    picos_visitados = len({c.pico_id for c in checkins})
    return render(
        request,
        "monitor/historico.html",
        {
            "checkins": checkins,
            "total_checkins": len(checkins),
            "picos_visitados": picos_visitados,
        },
    )


@never_cache
def previsao_view(request):
    picos = list(Pico.objects.select_related("cidade", "cidade__estado").order_by("nome"))
    pico_get_raw = (request.GET.get("pico") or "").strip()

    if pico_get_raw:
        pico_alvo = next((p for p in picos if str(p.id) == pico_get_raw), None)
        if pico_alvo is None:
            pico_alvo = get_object_or_404(Pico, pk=pico_get_raw)
        if not pico_alvo.slug:
            pico_alvo.slug = slugify(f"{pico_alvo.nome}-{pico_alvo.pk}")
            pico_alvo.save(update_fields=["slug"])
        query = _montar_query_filtros(
            modalidade=(request.GET.get("modalidade") or "").strip(),
            janela=(request.GET.get("janela") or "").strip().lower(),
        )
        destino = reverse("monitor:pico_detalhe", kwargs={"slug": pico_alvo.slug})
        return redirect(f"{destino}?{query}" if query else destino, permanent=True)

    contexto = _montar_contexto_previsao(request, pico_selecionado=None, picos=picos)
    return render(request, "monitor/previsao.html", contexto)


@never_cache
def pico_detalhe(request, slug: str):
    picos = list(Pico.objects.select_related("cidade", "cidade__estado").order_by("nome"))
    pico = next((p for p in picos if p.slug == slug), None)
    if pico is None:
        pico = get_object_or_404(
            Pico.objects.select_related("cidade", "cidade__estado"),
            slug=slug,
        )
    contexto = _montar_contexto_previsao(request, pico_selecionado=pico, picos=picos)
    return render(request, "monitor/previsao.html", contexto)


@login_required
def registrar_checkin(request):
    if request.method != "POST":
        return redirect("monitor:previsao")

    _, pico_selecionado, modalidade_ativa = _resolver_pico_e_modalidade(request)
    janela_ativa = _resolver_janela(request)
    if not pico_selecionado:
        return redirect("monitor:previsao")

    nota_raw = (request.POST.get("avaliacao_pico") or request.POST.get("nota") or "").strip()
    comentario = (request.POST.get("comentario") or "").strip()
    foto = request.FILES.get("foto")
    bateu_raw = request.POST.get("bateu_com_previsao")
    bateu_com_previsao = bateu_raw in ("1", "true", "True", "on") if bateu_raw is not None else True

    try:
        avaliacao_pico = int(nota_raw)
    except ValueError:
        avaliacao_pico = -1

    if avaliacao_pico < 0 or avaliacao_pico > 5:
        messages.error(request, "Escolha uma nota de 0 a 5 para o check-in.")
    elif not foto:
        messages.error(request, "Tire uma foto do pico na câmera para registrar o check-in.")
    else:
        checkin = CheckIn(
            usuario=request.user,
            pico=pico_selecionado,
            modalidade=modalidade_ativa,
            data_hora_sessao=timezone.now(),
            avaliacao_pico=avaliacao_pico,
            comentario=comentario[:240],
            foto=foto,
            bateu_com_previsao=bateu_com_previsao,
        )
        try:
            checkin.full_clean()
            checkin.save()
            PontuacaoEvento.objects.create(
                usuario=request.user,
                tipo_evento="CHECKIN",
                pontos=15,
                modalidade=modalidade_ativa,
                data_referencia=timezone.localdate(),
            )
            messages.success(
                request,
                f"Check-in ({avaliacao_pico}/5) salvo em {pico_selecionado.nome}!",
            )
        except ValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            messages.error(request, msg)

    origem = (request.POST.get("next") or "").strip()
    query = _montar_query_navegacao(
        pico_id=pico_selecionado.id,
        modalidade=modalidade_ativa,
        janela=janela_ativa,
    )
    if origem == "mural":
        return redirect(f"{reverse('monitor:mural')}?{query}")
    if origem == "feed":
        return redirect(f"{reverse('monitor:feed')}?{query}")
    return redirect(f"{reverse('monitor:previsao')}?{query}")


@login_required
def reagir_checkin(request, checkin_id: int):
    if request.method != "POST":
        return redirect("monitor:feed")

    checkin = get_object_or_404(CheckIn, pk=checkin_id)
    emoji = (request.POST.get("emoji") or "foguinho").strip()
    if emoji not in dict(ReacaoCheckIn.EMOJI_CHOICES):
        emoji = "foguinho"

    autor_nome = (request.POST.get("autor_nome") or "").strip()
    if not autor_nome:
        autor_nome = _nome_publico_usuario(request.user)

    _, criada = ReacaoCheckIn.objects.get_or_create(
        checkin=checkin,
        emoji=emoji,
        autor_nome=autor_nome[:80],
    )

    if criada and checkin.usuario:
        PontuacaoEvento.objects.create(
            usuario=checkin.usuario,
            tipo_evento="REACAO",
            pontos=1,
            modalidade=checkin.modalidade,
            data_referencia=timezone.localdate(),
        )

    pico_id = request.POST.get("pico") or checkin.pico_id
    modalidade = request.POST.get("modalidade") or checkin.modalidade or "surf"
    janela = _resolver_janela(request)
    query = _montar_query_navegacao(pico_id=pico_id, modalidade=modalidade, janela=janela)
    return redirect(f"{reverse('monitor:feed')}?{query}")


@never_cache
def mural_bora(request):
    if not request.user.is_authenticated:
        return _render_bloqueio_comunidade(request, "mural")

    picos, pico_padrao, modalidade_ativa = _resolver_pico_e_modalidade(request)
    pico_get_raw = (request.GET.get("pico") or "").strip()
    if pico_get_raw:
        pico_selecionado = next((p for p in picos if str(p.id) == pico_get_raw), None)
    else:
        pico_selecionado = None
    modalidade_get_raw = (request.GET.get("modalidade") or "").strip()
    if not modalidade_get_raw:
        modalidade_ativa = ""
    janela_ativa = _resolver_janela(request)
    aba_raw = (request.GET.get("aba") or request.POST.get("aba") or "bora").strip().lower()
    aba = aba_raw if aba_raw in ("bora", "trips") else "bora"

    erro = None
    form_trip = AnuncioTripForm()

    if request.method == "POST":
        form_tipo = (request.POST.get("form_tipo") or "bora").strip().lower()

        if form_tipo == "anuncio_trip":
            form_trip = AnuncioTripForm(request.POST)
            if form_trip.is_valid():
                anuncio = form_trip.save(commit=False)
                anuncio.autor = request.user
                anuncio.save()
                form_trip.save_m2m()
                messages.success(request, "Anúncio de trip/parceiro publicado no mural!")
                query = _montar_query_navegacao(
                    pico_id=pico_selecionado.id if pico_selecionado else None,
                    modalidade=modalidade_ativa,
                    janela=janela_ativa,
                    aba="trips",
                )
                return redirect(f"{reverse('monitor:mural')}?{query}")
            aba = "trips"
            erro = "Confira os campos do anúncio antes de publicar."
        else:
            pico_post = pico_selecionado or pico_padrao
            if pico_post:
                autor_nome = (request.POST.get("autor_nome") or "").strip()
                if not autor_nome:
                    autor_nome = _nome_publico_usuario(request.user)

                disponiveis_post = modalidades_disponiveis_para_pico(pico_post)
                modalidade_post = (request.POST.get("modalidade") or modalidade_ativa).strip()
                if modalidade_post not in disponiveis_post:
                    modalidade_post = disponiveis_post[0]

                mensagem = (request.POST.get("mensagem") or "").strip()
                horario_raw = (request.POST.get("horario_alvo") or "").strip()

                tz = timezone.get_current_timezone()
                horario_alvo = None
                if horario_raw:
                    try:
                        dt_naive = timezone.datetime.fromisoformat(horario_raw)
                        horario_alvo = (
                            timezone.make_aware(dt_naive, tz)
                            if timezone.is_naive(dt_naive)
                            else dt_naive.astimezone(tz)
                        )
                    except ValueError:
                        horario_alvo = None

                if horario_alvo is None:
                    horario_alvo = timezone.localtime(timezone.now()).replace(
                        minute=0, second=0, microsecond=0
                    )

                if not mensagem:
                    erro = "Escreva uma mensagem curta convidando a galera."
                else:
                    PostagemMural.objects.create(
                        pico=pico_post,
                        modalidade=modalidade_post,
                        autor=request.user,
                        autor_nome=autor_nome[:80],
                        horario_alvo=horario_alvo,
                        mensagem=mensagem[:280],
                    )
                    PontuacaoEvento.objects.create(
                        usuario=request.user,
                        tipo_evento="AVISO_MURAL",
                        pontos=10,
                        modalidade=modalidade_post,
                        data_referencia=timezone.localdate(),
                    )
                    query = _montar_query_navegacao(
                        pico_id=pico_post.id,
                        modalidade=modalidade_post,
                        janela=janela_ativa,
                        aba="bora",
                    )
                    return redirect(f"{reverse('monitor:mural')}?{query}")

    pacote = obter_pacote_previsao(pico_selecionado, modalidade_ativa) if pico_selecionado else None

    postagens_qs = (
        PostagemMural.objects.select_related("pico", "autor", "autor__perfil")
        .prefetch_related("presencas")
        .annotate(total_bora=Count("presencas"))
    )
    anuncios_qs = (
        AnuncioTrip.objects.filter(ativo=True)
        .select_related("cidade_origem", "autor", "autor__perfil")
        .prefetch_related("picos_rota")
    )

    if pico_selecionado:
        postagens_qs = postagens_qs.filter(pico=pico_selecionado)
        anuncios_qs = anuncios_qs.filter(picos_rota=pico_selecionado)

    filtro_todas_modalidades = request.GET.get("todas_modalidades") == "1"
    if not filtro_todas_modalidades and modalidade_ativa:
        postagens_qs = postagens_qs.filter(modalidade=modalidade_ativa)

    categoria_filtro = (request.GET.get("categoria") or "").strip()
    categorias_validas = dict(AnuncioTrip.Categoria.choices)
    if categoria_filtro in categorias_validas:
        anuncios_qs = anuncios_qs.filter(categoria=categoria_filtro)
    else:
        categoria_filtro = ""

    agora_local = timezone.localtime(timezone.now())
    horario_padrao_input = agora_local.strftime("%Y-%m-%dT%H:00")

    contexto = {
        "picos": picos,
        "pacote": pacote,
        "pico_selecionado": pico_selecionado,
        "modalidade_ativa": modalidade_ativa,
        "janela_ativa": janela_ativa,
        "aba": aba,
        "categoria_filtro": categoria_filtro,
        "categorias_trip": list(AnuncioTrip.Categoria.choices),
        "filtro_todas_modalidades": filtro_todas_modalidades,
        "postagens": list(postagens_qs[:30]),
        "anuncios": list(anuncios_qs[:30]),
        "form_trip": form_trip,
        "horario_padrao_input": horario_padrao_input,
        "erro": erro,
    }
    return render(request, "monitor/mural.html", contexto)


@login_required
def confirmar_bora(request, post_id: int):
    if request.method != "POST":
        return redirect("monitor:mural")

    postagem = get_object_or_404(PostagemMural, pk=post_id)

    participante = (request.POST.get("participante_nome") or "").strip()
    if not participante:
        participante = _nome_publico_usuario(request.user)

    PresencaMural.objects.get_or_create(
        postagem=postagem,
        participante_nome=participante[:80],
        defaults={"usuario": request.user},
    )

    pico_id = request.POST.get("pico") or postagem.pico_id
    modalidade = request.POST.get("modalidade") or postagem.modalidade
    janela = _resolver_janela(request)
    query = _montar_query_navegacao(pico_id=pico_id, modalidade=modalidade, janela=janela, aba="bora")
    return redirect(f"{reverse('monitor:mural')}?{query}")


@never_cache
def feed_tarefas(request):
    if not request.user.is_authenticated:
        return _render_bloqueio_comunidade(request, "feed")

    picos, _, modalidade_padrao = _resolver_pico_e_modalidade(request)
    pico_get_raw = (request.GET.get("pico") or "").strip()
    if pico_get_raw:
        pico_selecionado = next((p for p in picos if str(p.id) == pico_get_raw), None)
    else:
        pico_selecionado = None

    modalidade_get_raw = (request.GET.get("modalidade") or "").strip()
    modalidade_ativa = (
        modalidade_get_raw
        if modalidade_get_raw
        else (modalidade_padrao if pico_selecionado else "")
    )
    janela_ativa = _resolver_janela(request)
    pacote = obter_pacote_previsao(pico_selecionado, modalidade_ativa) if pico_selecionado else None

    ordem_feed = (request.GET.get("ordem") or "recentes").strip().lower()
    if ordem_feed not in ("recentes", "antigos"):
        ordem_feed = "recentes"

    estados = list(Estado.objects.order_by("sigla"))
    cidades = list(Cidade.objects.select_related("estado").order_by("nome"))

    usuario_ref = request.user
    perfil_usuario, _ = PerfilUsuario.objects.get_or_create(usuario=usuario_ref)
    total_checkins_user, picos_user, mural_user = _metricas_engajamento_usuario(usuario_ref)
    _avaliar_e_concluir_tarefas(usuario_ref, metricas=(total_checkins_user, picos_user, mural_user))

    checkins_qs = CheckIn.objects.select_related(
        "pico", "pico__cidade", "pico__cidade__estado", "usuario", "usuario__perfil"
    ).prefetch_related("reacoes")
    postagens_qs = PostagemMural.objects.select_related(
        "pico", "pico__cidade", "pico__cidade__estado", "autor", "autor__perfil"
    ).prefetch_related("presencas")

    if pico_selecionado:
        checkins_qs = checkins_qs.filter(pico=pico_selecionado)
        postagens_qs = postagens_qs.filter(pico=pico_selecionado)

    eventos_feed = []
    for c in checkins_qs[:15]:
        autor_label = _nome_publico_usuario(c.usuario)
        resumo_txt = c.comentario.strip() or f"Registrou nota {c.avaliacao_pico}/5 em {c.pico.nome}."
        reacoes_lista = list(c.reacoes.all())
        contagem_reacoes = {
            "foguinho": sum(1 for r in reacoes_lista if r.emoji == "foguinho"),
            "onda": sum(1 for r in reacoes_lista if r.emoji == "onda"),
            "hangloose": sum(1 for r in reacoes_lista if r.emoji == "hangloose"),
        }
        cidade_uf = ""
        if c.pico.cidade:
            cidade_uf = f"{c.pico.cidade.nome}/{c.pico.cidade.estado.sigla}"

        eventos_feed.append({
            "tipo": "Check-in",
            "checkin_id": c.id,
            "avatar_url": _avatar_url_usuario(c.usuario),
            "titulo": f"{autor_label} • {c.avaliacao_pico}/5 ({c.get_modalidade_display()})",
            "detalhe": f"{c.pico.nome}{f' ({cidade_uf})' if cidade_uf else ''} — {resumo_txt}",
            "foto_url": c.foto.url if c.foto else "",
            "reacoes": contagem_reacoes,
            "data_ordem": c.criado_em,
            "data_fmt": timezone.localtime(c.criado_em).strftime("%d/%m %H:%M"),
        })

    for p in postagens_qs[:15]:
        cidade_uf = ""
        if p.pico.cidade:
            cidade_uf = f"{p.pico.cidade.nome}/{p.pico.cidade.estado.sigla}"
        autor_label = p.autor_nome or _nome_publico_usuario(p.autor)
        eventos_feed.append({
            "tipo": "Mural Bora?",
            "checkin_id": None,
            "avatar_url": _avatar_url_usuario(p.autor),
            "titulo": f"{autor_label} chamou para {p.get_modalidade_display()}",
            "detalhe": f"{p.pico.nome}{f' ({cidade_uf})' if cidade_uf else ''} ({timezone.localtime(p.horario_alvo).strftime('%d/%m %H:%M')}) — {p.mensagem}",
            "foto_url": "",
            "reacoes": None,
            "data_ordem": p.criado_em,
            "data_fmt": timezone.localtime(p.criado_em).strftime("%d/%m %H:%M"),
        })

    eventos_feed.sort(
        key=lambda item: item["data_ordem"],
        reverse=(ordem_feed != "antigos"),
    )

    concluidas_ids = set(
        ConclusaoTarefa.objects.filter(usuario=usuario_ref).values_list("tarefa_id", flat=True)
    )

    tarefas_itens = []
    for t in Tarefa.objects.filter(ativo=True).order_by("id"):
        if t.categoria == "FREQUENCIA":
            atual = total_checkins_user
        elif t.categoria == "EXPLORACAO":
            atual = picos_user
        else:
            atual = mural_user

        meta = max(1, t.meta_requisito)
        pct = min(100, int((atual / meta) * 100))
        tarefas_itens.append({
            "obj": t,
            "atual": atual,
            "meta": meta,
            "pct": pct,
            "concluida": t.id in concluidas_ids,
        })

    contexto = {
        "picos": picos,
        "estados": estados,
        "cidades": cidades,
        "pacote": pacote,
        "pico_selecionado": pico_selecionado,
        "modalidade_ativa": modalidade_ativa,
        "janela_ativa": janela_ativa,
        "ordem_feed": ordem_feed,
        "eventos_feed": eventos_feed[:25],
        "tarefas_itens": tarefas_itens,
        "perfil_usuario": perfil_usuario,
    }
    return render(request, "monitor/feed.html", contexto)


@login_required
def concluir_tarefa(request, tarefa_id: int):
    if request.method != "POST":
        return redirect("monitor:feed")

    _, pico_selecionado, modalidade_ativa = _resolver_pico_e_modalidade(request)
    janela_ativa = _resolver_janela(request)
    tarefa = get_object_or_404(Tarefa, pk=tarefa_id, ativo=True)
    usuario = request.user

    _, criada = ConclusaoTarefa.objects.get_or_create(usuario=usuario, tarefa=tarefa)
    if criada:
        PontuacaoEvento.objects.create(
            usuario=usuario,
            tipo_evento="TAREFA",
            pontos=tarefa.pontos_recompensa,
            data_referencia=timezone.localdate(),
        )
        messages.success(request, f"Tarefa '{tarefa.titulo}' concluída (+{tarefa.pontos_recompensa} pts)!")
    else:
        messages.info(request, f"A tarefa '{tarefa.titulo}' já estava concluída.")

    query = _montar_query_navegacao(
        pico_id=pico_selecionado.id if pico_selecionado else None,
        modalidade=modalidade_ativa,
        janela=janela_ativa,
    )
    destino = reverse("monitor:feed")
    return redirect(f"{destino}?{query}" if query else destino)


@never_cache
def rankings_view(request):
    if not request.user.is_authenticated:
        return _render_bloqueio_comunidade(request, "rankings")

    picos, _, modalidade_padrao = _resolver_pico_e_modalidade(request)
    pico_get_raw = (request.GET.get("pico") or "").strip()
    if pico_get_raw:
        pico_selecionado = next((p for p in picos if str(p.id) == pico_get_raw), None)
    else:
        pico_selecionado = None

    modalidade_get_raw = (request.GET.get("modalidade") or "").strip()
    modalidade_ativa = (
        modalidade_get_raw
        if modalidade_get_raw
        else (modalidade_padrao if pico_selecionado else "")
    )
    janela_ativa = _resolver_janela(request)
    pacote = obter_pacote_previsao(pico_selecionado, modalidade_ativa) if pico_selecionado else None

    periodo = (request.GET.get("periodo") or "geral").strip().lower()
    if periodo not in ("geral", "mes", "quinzenal"):
        periodo = "geral"

    filtro_modalidade = (request.GET.get("filtro_modalidade") or "todas").strip()
    modalidades_validas = dict(CheckIn.MODALIDADE_CHOICES)
    if filtro_modalidade != "todas" and filtro_modalidade not in modalidades_validas:
        filtro_modalidade = "todas"

    hoje = timezone.localdate()
    eventos_qs = PontuacaoEvento.objects.select_related("usuario")
    checkins_qs = CheckIn.objects.select_related("usuario", "pico")
    tarefas_concluidas_qs = ConclusaoTarefa.objects.all()

    if periodo == "quinzenal":
        inicio_data = hoje - timedelta(days=15)
        eventos_qs = eventos_qs.filter(data_referencia__gte=inicio_data)
        checkins_qs = checkins_qs.filter(data_hora_sessao__date__gte=inicio_data)
        tarefas_concluidas_qs = tarefas_concluidas_qs.filter(concluido_em__date__gte=inicio_data)
    elif periodo == "mes":
        inicio_data = hoje.replace(day=1)
        eventos_qs = eventos_qs.filter(data_referencia__gte=inicio_data)
        checkins_qs = checkins_qs.filter(data_hora_sessao__date__gte=inicio_data)
        tarefas_concluidas_qs = tarefas_concluidas_qs.filter(concluido_em__date__gte=inicio_data)

    if filtro_modalidade != "todas":
        eventos_qs = eventos_qs.filter(modalidade=filtro_modalidade)
        checkins_qs = checkins_qs.filter(modalidade=filtro_modalidade)

    if pico_selecionado:
        checkins_qs = checkins_qs.filter(pico=pico_selecionado)

    pontos_por_usuario = {
        row["usuario_id"]: row["total_pontos"] or 0
        for row in eventos_qs.values("usuario_id").annotate(total_pontos=Sum("pontos"))
        if row["usuario_id"] is not None
    }

    checkins_por_usuario = {
        row["usuario_id"]: row["total_checkins"] or 0
        for row in checkins_qs.values("usuario_id").annotate(total_checkins=Count("id"))
        if row["usuario_id"] is not None
    }

    tarefas_por_usuario = {
        row["usuario_id"]: row["total_tarefas"] or 0
        for row in tarefas_concluidas_qs.values("usuario_id").annotate(total_tarefas=Count("id"))
        if row["usuario_id"] is not None
    }

    usuarios_ids = (
        set(pontos_por_usuario.keys())
        | set(checkins_por_usuario.keys())
        | set(tarefas_por_usuario.keys())
    )
    ranking_lista = []

    for u in User.objects.filter(id__in=usuarios_ids).select_related("perfil"):
        pts = pontos_por_usuario.get(u.id, 0)
        qtd_checkins = checkins_por_usuario.get(u.id, 0)
        qtd_tarefas = tarefas_por_usuario.get(u.id, 0)
        nome_exibicao = _nome_publico_usuario(u)
        ranking_lista.append({
            "usuario": u,
            "nome": nome_exibicao,
            "avatar_url": _avatar_url_usuario(u),
            "pontos": pts,
            "checkins": qtd_checkins,
            "tarefas": qtd_tarefas,
        })

    ranking_lista.sort(key=lambda item: (-item["pontos"], -item["checkins"], item["nome"].lower()))
    for idx, item in enumerate(ranking_lista, start=1):
        item["posicao"] = idx

    contexto = {
        "picos": picos,
        "pacote": pacote,
        "pico_selecionado": pico_selecionado,
        "modalidade_ativa": modalidade_ativa,
        "janela_ativa": janela_ativa,
        "ranking": ranking_lista,
        "periodo_ativo": periodo,
        "filtro_modalidade_ativa": filtro_modalidade,
        "modalidades_opcoes": list(CheckIn.MODALIDADE_CHOICES),
    }
    return render(request, "monitor/rankings.html", contexto)


@require_GET
def cron_atualizar_previsoes(request):
    token_esperado = os.getenv("CRON_TOKEN", "").strip()
    token_recebido = (request.GET.get("token") or "").strip()

    if not token_esperado or not hmac.compare_digest(token_recebido, token_esperado):
        return HttpResponseForbidden("Token inválido.")

    try:
        dias = int(request.GET.get("dias") or DIAS_ATUALIZACAO_PADRAO)
    except ValueError:
        dias = DIAS_ATUALIZACAO_PADRAO
    dias = max(1, min(dias, 7))

    ambiente = (request.GET.get("ambiente") or "").strip().upper()
    if ambiente not in ("MAR", "LAGOA"):
        ambiente = None

    pico_id_raw = (request.GET.get("pico_id") or "").strip()
    pico_id = None
    if pico_id_raw:
        try:
            pico_id = int(pico_id_raw)
        except ValueError:
            logger.warning("Parâmetro pico_id inválido no cron: %s", pico_id_raw)
            pico_id = None

    sem_cache = (request.GET.get("sem_cache") or "").strip().lower() in ("1", "true", "yes")

    with _CRON_LOCK:
        try:
            em_andamento = bool(cache.get(_CRON_CACHE_KEY))
        except Exception:
            logger.exception("Erro ao ler chave de lock do cron no cache")
            em_andamento = False

        if em_andamento:
            return JsonResponse(
                {
                    "status": "em_andamento",
                    "mensagem": "Atualização de previsões já está em execução em segundo plano.",
                },
                status=200,
            )

        try:
            cache.set(_CRON_CACHE_KEY, True, timeout=_CRON_CACHE_TTL_S)
        except Exception:
            logger.exception("Erro ao gravar chave de lock do cron no cache")
            return JsonResponse(
                {
                    "status": "erro_lock",
                    "mensagem": "Não foi possível adquirir o lock de execução no cache.",
                },
                status=503,
            )

    thread = threading.Thread(
        target=_executar_atualizacao_em_background,
        args=(dias, ambiente, pico_id, sem_cache),
        daemon=True,
    )
    thread.start()

    detalhe = f" (pico_id={pico_id})" if pico_id is not None else (f" ({ambiente})" if ambiente else "")
    return JsonResponse(
        {
            "status": "ok",
            "mensagem": f"Atualização iniciada em segundo plano para {dias} dia(s){detalhe}.",
        },
        status=200,
    )


@require_GET
@cache_control(public=True, max_age=120)
def api_picos(request):
    cache_key = "swellnow_api_picos_v3"
    dados = cache.get(cache_key)
    if dados is None:
        qs = (
            Pico.objects.select_related("cidade", "cidade__estado")
            .only(
                "id",
                "slug",
                "nome",
                "ambiente",
                "cidade_id",
                "cidade__nome",
                "cidade__estado__sigla",
            )
            .order_by("nome")
        )
        picos_lista = list(qs)
        pico_ids = [p.id for p in picos_lista]

        resumo_por_pico = {}
        try:
            from monitor.models import PrevisaoHoraria

            limite_futuro = timezone.now() + timedelta(hours=3)
            ultimas = (
                PrevisaoHoraria.objects.filter(
                    pico_id__in=pico_ids,
                    data_hora__lte=limite_futuro,
                )
                .order_by("pico_id", "-data_hora")
                .distinct("pico_id")
                .only(
                    "pico_id",
                    "data_hora",
                    "ondulacao_principal_m",
                    "onda_total_m",
                    "ondulacao_principal_s",
                    "onda_total_s",
                    "swell_dir_graus",
                    "vento_kt",
                    "vento_kmh",
                    "vento_dir_graus",
                )
            )
            for item in ultimas:
                resumo_por_pico[item.pico_id] = {
                    "onda_m": (
                        item.ondulacao_principal_m
                        if item.ondulacao_principal_m is not None
                        else item.onda_total_m
                    ),
                    "periodo_s": (
                        item.ondulacao_principal_s
                        if item.ondulacao_principal_s is not None
                        else item.onda_total_s
                    ),
                    "swell_dir": item.swell_dir_graus,
                    "vento_kt": item.vento_kt,
                    "vento_kmh": item.vento_kmh,
                    "vento_dir": item.vento_dir_graus,
                }
        except Exception:
            logger.exception("Falha ao carregar resumo de PrevisaoHoraria em api_picos")
            resumo_por_pico = {}

        dados = [
            {
                "id": p.id,
                "slug": p.slug or "",
                "nome": p.nome,
                "ambiente": p.ambiente,
                "ambiente_display": p.get_ambiente_display(),
                "cidade_id": p.cidade_id or "",
                "cidade_nome": p.cidade.nome if p.cidade else "",
                "estado": (
                    p.cidade.estado.sigla
                    if (p.cidade and p.cidade.estado)
                    else ""
                ),
                "onda_m": (res := resumo_por_pico.get(p.id) or {}).get("onda_m"),
                "periodo_s": res.get("periodo_s"),
                "swell_dir": res.get("swell_dir"),
                "vento_kt": res.get("vento_kt"),
                "vento_kmh": res.get("vento_kmh"),
                "vento_dir": res.get("vento_dir"),
            }
            for p in picos_lista
        ]
        cache.set(cache_key, dados, timeout=180)

    return JsonResponse(
        {"picos": dados},
        safe=True,
        json_dumps_params={"ensure_ascii": False},
    )


@never_cache
def estado_detalhe(request, sigla: str):
    sigla_limpa = (sigla or "").strip().upper()
    estado = get_object_or_404(Estado, sigla__iexact=sigla_limpa)

    cidades = list(
        Cidade.objects.filter(estado=estado)
        .annotate(total_picos=Count("picos"))
        .order_by("nome")
    )
    picos = list(
        Pico.objects.filter(cidade__estado=estado)
        .exclude(slug__isnull=True)
        .exclude(slug="")
        .select_related("cidade", "cidade__estado")
        .order_by("nome")
    )
    picos_mar = [p for p in picos if (p.ambiente or "").upper() == "MAR"]
    picos_lagoa = [p for p in picos if (p.ambiente or "").upper() == "LAGOA"]

    canonical_url = (
        f"{SITE_BASE_URL}"
        f"{reverse('monitor:estado_detalhe', kwargs={'sigla': estado.sigla.lower()})}"
    )
    seo_title = f"Previsão de ondas e vento no {estado.nome} ({estado.sigla}) | SwellNow"
    seo_description = (
        f"Acompanhe {len(picos)} picos de mar e lagoas no {estado.nome} "
        f"({len(picos_mar)} de surfe e {len(picos_lagoa)} de kitesurf/lagoa) no SwellNow."
    )

    return render(
        request,
        "monitor/localidade.html",
        {
            "tipo_localidade": "estado",
            "estado": estado,
            "cidade": None,
            "cidades": cidades,
            "picos": picos,
            "picos_mar": picos_mar,
            "picos_lagoa": picos_lagoa,
            "total_picos": len(picos),
            "seo_title": seo_title,
            "seo_description": seo_description,
            "canonical_url": canonical_url,
        },
    )


@never_cache
def cidade_detalhe(request, sigla: str, cidade_slug: str):
    sigla_limpa = (sigla or "").strip().upper()
    estado = get_object_or_404(Estado, sigla__iexact=sigla_limpa)

    cidades_estado = list(Cidade.objects.filter(estado=estado).order_by("nome"))
    cidade = next(
        (c for c in cidades_estado if slugify(c.nome) == (cidade_slug or "").strip().lower()),
        None,
    )
    if cidade is None:
        return redirect("monitor:estado_detalhe", sigla=estado.sigla.lower())

    picos = list(
        Pico.objects.filter(cidade=cidade)
        .exclude(slug__isnull=True)
        .exclude(slug="")
        .select_related("cidade", "cidade__estado")
        .order_by("nome")
    )
    picos_mar = [p for p in picos if (p.ambiente or "").upper() == "MAR"]
    picos_lagoa = [p for p in picos if (p.ambiente or "").upper() == "LAGOA"]

    slug_canonico = slugify(cidade.nome)
    canonical_url = (
        f"{SITE_BASE_URL}"
        f"{reverse('monitor:cidade_detalhe', kwargs={'sigla': estado.sigla.lower(), 'cidade_slug': slug_canonico})}"
    )
    seo_title = f"Previsão em {cidade.nome} ({estado.sigla}) hoje | SwellNow"
    seo_description = (
        f"Previsão de ondas e vento em {cidade.nome}, {estado.sigla}: "
        f"{len(picos_mar)} picos de mar e {len(picos_lagoa)} lagoas no SwellNow."
    )

    return render(
        request,
        "monitor/localidade.html",
        {
            "tipo_localidade": "cidade",
            "estado": estado,
            "cidade": cidade,
            "cidades": cidades_estado,
            "picos": picos,
            "picos_mar": picos_mar,
            "picos_lagoa": picos_lagoa,
            "total_picos": len(picos),
            "seo_title": seo_title,
            "seo_description": seo_description,
            "canonical_url": canonical_url,
        },
    )