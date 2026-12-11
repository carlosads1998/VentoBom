from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MONITOR_DIR = BASE_DIR / "monitor"
SERVICES_DIR = MONITOR_DIR / "services"
MGMT_CMD_DIR = MONITOR_DIR / "management" / "commands"
TEMPLATES_DIR = BASE_DIR / "templates" / "monitor"
STATIC_JS_DIR = BASE_DIR / "static" / "js"

SERVICES_DIR.mkdir(parents=True, exist_ok=True)
MGMT_CMD_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
STATIC_JS_DIR.mkdir(parents=True, exist_ok=True)

# 1. monitor/models.py
models_code = """from django.db import models

class Estado(models.Model):
    sigla = models.CharField(max_length=2, unique=True)
    nome = models.CharField(max_length=50)

    class Meta:
        ordering = ["sigla"]

    def __str__(self):
        return f"{self.nome} ({self.sigla})"

class Cidade(models.Model):
    estado = models.ForeignKey(Estado, on_delete=models.CASCADE, related_name="cidades")
    nome = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)

    class Meta:
        unique_together = ("estado", "slug")
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} - {self.estado.sigla}"

class Pico(models.Model):
    cidade = models.ForeignKey(Cidade, on_delete=models.CASCADE, related_name="picos")
    nome = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    angulo_costa = models.IntegerField(help_text="Azimute 0-360° para onde a praia olha")
    tipo_fundo = models.CharField(max_length=30, default="areia")
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nome} ({self.cidade.nome})"

class PrevisaoHoraria(models.Model):
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="previsoes")
    data_hora = models.DateTimeField()
    onda_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    onda_periodo_s = models.IntegerField(null=True)
    onda_direcao_graus = models.IntegerField(null=True)
    vento_velocidade_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True)
    vento_rajada_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True)
    vento_direcao_graus = models.IntegerField(null=True)
    mare_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("pico", "data_hora")
        ordering = ["data_hora"]
"""

# 2. monitor/services/__init__.py (Motor de Score Explicável + Segurança + Melhor Horário)
services_code = """def graus_para_bussola(graus) -> str:
    if graus is None:
        return "--"
    direcoes = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    idx = round(int(graus) / 22.5) % 16
    return direcoes[idx]

def classificar_vento(angulo_costa: int, direcao_vento: int) -> tuple[str, str]:
    if direcao_vento is None:
        return ("Indefinido", "Neutro")
    diff = abs((direcao_vento - angulo_costa + 180) % 360 - 180)
    if diff >= 135:
        return ("Terral", "Offshore")
    elif 45 < diff < 135:
        return ("Cruzado", "Side-shore")
    return ("Maral", "Onshore")

def avaliar_seguranca(altura: float, vento_kmh: float, rajada_kmh: float, esporte: str) -> list[dict]:
    alertas = []
    if rajada_kmh >= 40 or vento_kmh >= 30:
        alertas.append({
            "nivel": "perigo",
            "titulo": "Alerta de Vento Forte",
            "descricao": f"Rajadas de até {rajada_kmh:.0f} km/h. Risco elevado para embarcações leves e iniciantes."
        })
    if altura >= 2.0:
        alertas.append({
            "nivel": "perigo",
            "titulo": "Aviso de Mar Agitado / Ressaca",
            "descricao": f"Ondulação atingindo {altura:.1f}m. Forte correnteza na arrebentação."
        })
    if esporte == "natacao" and altura >= 0.9:
        alertas.append({
            "nivel": "atencao",
            "titulo": "Atenção para Natação / SUP",
            "descricao": f"Ondas de {altura:.1f}m geram rebentação e risco de corrente de retorno."
        })
    return alertas

def calcular_score(previsao, esporte: str, angulo_costa: int) -> dict:
    altura = float(previsao.onda_altura_m or 0)
    periodo = int(previsao.onda_periodo_s or 0)
    vento_kmh = float(previsao.vento_velocidade_kmh or 0)
    rajada_kmh = float(previsao.vento_rajada_kmh or 0)
    tipo_vento, termo_tecnico = classificar_vento(angulo_costa, previsao.vento_direcao_graus)
    
    nota = 5.0
    fatores_positivos = []
    fatores_negativos = []

    if esporte == "surf":
        if 0.8 <= altura <= 2.4:
            nota += 2.5
            fatores_positivos.append(f"Tamanho ideal de onda ({altura:.2f}m)")
        elif 0.5 <= altura < 0.8:
            nota += 0.5
            fatores_negativos.append(f"Ondulação pequena ({altura:.2f}m)")
        else:
            nota -= 2.5
            fatores_negativos.append(f"Mar muito flat ({altura:.2f}m)")

        if periodo >= 11:
            nota += 1.5
            fatores_positivos.append(f"Bom período de ondulação ({periodo}s)")
        elif periodo >= 8:
            nota += 0.5
            fatores_positivos.append(f"Período regular ({periodo}s)")
        else:
            nota -= 1.0
            fatores_negativos.append(f"Período curto / vaga ({periodo}s)")

        if tipo_vento == "Terral" and vento_kmh <= 22:
            nota += 1.5
            fatores_positivos.append(f"Vento Terral / {termo_tecnico} ({vento_kmh:.0f} km/h)")
        elif tipo_vento == "Cruzado" and vento_kmh <= 18:
            nota += 0.5
            fatores_positivos.append(f"Vento Cruzado moderado ({vento_kmh:.0f} km/h)")
        elif tipo_vento == "Maral" and vento_kmh > 16:
            nota -= 2.0
            fatores_negativos.append(f"Vento Maral / {termo_tecnico} mexendo o mar ({vento_kmh:.0f} km/h)")

        resumo = f"{altura:.1f}m ({periodo}s) • {tipo_vento}"

    elif esporte == "kite":
        vento_nos = vento_kmh / 1.852
        if 15 <= vento_nos <= 28:
            nota += 3.5
            fatores_positivos.append(f"Vento na faixa ideal ({vento_nos:.0f} nós)")
        elif 12 <= vento_nos < 15:
            nota += 1.0
            fatores_negativos.append(f"Vento marginal ({vento_nos:.0f} nós)")
        else:
            nota -= 3.0
            fatores_negativos.append(f"Vento insuficiente ({vento_nos:.0f} nós)")

        if tipo_vento in ["Cruzado", "Maral"]:
            nota += 1.5
            fatores_positivos.append(f"Direção segura ({tipo_vento} / {termo_tecnico})")
        elif tipo_vento == "Terral":
            nota -= 3.5
            fatores_negativos.append("Risco: vento Terral empurra para fora da costa")

        resumo = f"{vento_nos:.0f} nós • {tipo_vento}"

    elif esporte == "natacao":
        if altura <= 0.5:
            nota += 3.0
            fatores_positivos.append(f"Mar calmo / flat ({altura:.2f}m)")
        elif altura <= 0.8:
            nota += 0.5
            fatores_negativos.append(f"Pequena ondulação ({altura:.2f}m)")
        else:
            nota -= 3.5
            fatores_negativos.append(f"Ondas elevadas para natação ({altura:.2f}m)")

        if vento_kmh <= 14:
            nota += 2.0
            fatores_positivos.append(f"Brisa leve ({vento_kmh:.0f} km/h)")
        else:
            nota -= 1.5
            fatores_negativos.append(f"Vento moderado/forte ({vento_kmh:.0f} km/h)")

        resumo = f"Onda {altura:.1f}m • Vento {vento_kmh:.0f} km/h"

    else:
        resumo = f"{altura:.1f}m • {vento_kmh:.0f} km/h"

    nota_final = round(max(0.0, min(10.0, nota)), 1)
    if nota_final >= 8.0:
        status = "Favorável"
        veredito = "Sim, excelentes condições para entrar na água."
    elif nota_final >= 6.0:
        status = "Intermediário"
        veredito = "Condições praticáveis, mas com ressalvas."
    else:
        status = "Desfavorável"
        veredito = "Não recomendado para esta modalidade agora."

    alertas = avaliar_seguranca(altura, vento_kmh, rajada_kmh, esporte)

    return {
        "score": nota_final,
        "status": status,
        "veredito": veredito,
        "resumo": resumo,
        "tipo_vento": tipo_vento,
        "termo_tecnico": termo_tecnico,
        "positivos": fatores_positivos,
        "negativos": fatores_negativos,
        "alertas": alertas,
    }
"""

# 3. monitor/management/commands/atualizar_previsoes.py (Catálogo Nacional + Lote + Marés)
cmd_code = """import urllib.request
import json
from datetime import datetime
from django.core.management.base import BaseCommand
from django.utils.timezone import make_aware
from monitor.models import Estado, Cidade, Pico, PrevisaoHoraria

CATALOGO_NACIONAL = [
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Praia do Futuro", "praia-do-futuro", -3.7436, -38.4439, 65),
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Ponte Metálica", "ponte-metalica", -3.7192, -38.5150, 20),
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Beira Mar (Náutico)", "beira-mar-nautico", -3.7244, -38.4961, 15),
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Titanzinho", "titanzinho", -3.7131, -38.4639, 45),
    ("CE", "Ceará", "Caucaia", "caucaia", "Cumbuco", "cumbuco", -3.6269, -38.7242, 40),
    ("CE", "Ceará", "Aquiraz", "aquiraz", "Porto das Dunas", "porto-das-dunas", -3.8414, -38.3911, 60),
    ("CE", "Ceará", "Paracuru", "paracuru", "Quebra Mar (Paracuru)", "quebra-mar-paracuru", -3.4081, -39.0119, 35),
    ("CE", "Ceará", "Jijoca de Jericoacoara", "jericoacoara", "Praia Principal (Jeri)", "praia-principal-jeri", -2.7928, -40.5142, 330),
    ("RN", "Rio Grande do Norte", "Natal", "natal", "Ponta Negra", "ponta-negra", -5.8819, -35.1686, 75),
    ("RN", "Rio Grande do Norte", "Tibau do Sul", "tibau-do-sul", "Praia da Pipa (Madeiro)", "pipa-madeiro", -6.2242, -35.0608, 45),
    ("RN", "Rio Grande do Norte", "São Miguel do Gostoso", "sao-miguel-do-gostoso", "Ponta do Santo Cristo", "ponta-santo-cristo", -5.1208, -35.6331, 40),
    ("PE", "Pernambuco", "Ipojuca", "ipojuca", "Maracaípe", "maracaipe", -8.5269, -35.0044, 110),
    ("PE", "Pernambuco", "Fernando de Noronha", "fernando-de-noronha", "Cacimba do Padre", "cacimba-do-padre", -3.8542, -32.4414, 320),
    ("AL", "Alagoas", "Marechal Deodoro", "marechal-deodoro", "Praia do Francês", "praia-do-frances", -9.7689, -35.8414, 120),
    ("BA", "Bahia", "Salvador", "salvador", "Stella Maris", "stella-maris", -12.9442, -38.3347, 130),
    ("BA", "Bahia", "Itacaré", "itacare", "Praia da Tiririca", "praia-da-tiririca", -14.2797, -38.9864, 95),
    ("RJ", "Rio de Janeiro", "Rio de Janeiro", "rio-de-janeiro", "Arpoador", "arpoador", -22.9897, -43.1922, 185),
    ("RJ", "Rio de Janeiro", "Rio de Janeiro", "rio-de-janeiro", "Barra da Tijuca (Posto 5)", "barra-posto-5", -23.0122, -43.3214, 175),
    ("RJ", "Rio de Janeiro", "Saquarema", "saquarema", "Praia de Itaúna", "praia-de-itauna", -22.9369, -42.4950, 170),
    ("RJ", "Rio de Janeiro", "Arraial do Cabo", "arraial-do-cabo", "Praia Grande", "praia-grande-arraial", -22.9744, -42.0339, 210),
    ("SP", "São Paulo", "Ubatuba", "ubatuba", "Itamambuca", "itamambuca", -23.4014, -45.0061, 135),
    ("SP", "São Paulo", "São Sebastião", "sao-sebastiao", "Maresias", "maresias", -23.7919, -45.5625, 195),
    ("SP", "São Paulo", "Guarujá", "guaruja", "Praia do Tombo", "praia-do-tombo", -24.0144, -46.2731, 170),
    ("SC", "Santa Catarina", "Florianópolis", "florianopolis", "Praia Mole", "praia-mole", -27.6033, -48.4328, 105),
    ("SC", "Santa Catarina", "Florianópolis", "florianopolis", "Joaquina", "joaquina", -27.6289, -48.4486, 115),
    ("SC", "Santa Catarina", "Imbituba", "imbituba", "Praia do Rosa", "praia-do-rosa", -28.1258, -48.6369, 110),
    ("PR", "Paraná", "Matinhos", "matinhos", "Pico de Matinhos", "pico-de-matinhos", -25.8236, -48.5328, 125),
    ("RS", "Rio Grande do Sul", "Torres", "torres", "Praia dos Molhes", "praia-dos-molhes", -29.3278, -49.7186, 115),
    ("MA", "Maranhão", "Barreirinhas", "barreirinhas", "Atins", "atins", -2.5647, -42.7381, 45),
    ("PI", "Piauí", "Luís Correia", "luis-correia", "Barra Grande", "barra-grande-pi", -2.9036, -41.4044, 30),
    ("PA", "Pará", "Salinópolis", "salinopolis", "Praia do Atalaia", "praia-do-atalaia", -0.5961, -47.3197, 25),
]

class Command(BaseCommand):
    help = "Popula catálogo nacional e atualiza ondas, vento e maré em lote via Open-Meteo"

    def handle(self, *args, **kwargs):
        self.stdout.write("Sincronizando catálogo nacional...")
        for uf, est_nome, cid_nome, cid_slug, pico_nome, pico_slug, lat, lon, angulo in CATALOGO_NACIONAL:
            estado, _ = Estado.objects.get_or_create(sigla=uf, defaults={"nome": est_nome})
            cidade, _ = Cidade.objects.get_or_create(estado=estado, slug=cid_slug, defaults={"nome": cid_nome})
            Pico.objects.update_or_create(
                cidade=cidade,
                slug=pico_slug,
                defaults={
                    "nome": pico_nome,
                    "latitude": lat,
                    "longitude": lon,
                    "angulo_costa": angulo,
                    "ativo": True,
                }
            )

        picos = list(Pico.objects.filter(ativo=True).order_by("id"))
        self.stdout.write(f"Buscando previsões em lote para {len(picos)} picos do Brasil...")

        batch_size = 15
        for start in range(0, len(picos), batch_size):
            lote = picos[start:start + batch_size]
            lats = ",".join(str(p.latitude) for p in lote)
            lons = ",".join(str(p.longitude) for p in lote)

            marine_url = (
                f"https://marine-api.open-meteo.com/v1/marine?"
                f"latitude={lats}&longitude={lons}"
                f"&hourly=wave_height,wave_period,wave_direction,sea_level_height_msl"
                f"&forecast_days=2&timezone=America%2FFortaleza"
            )
            weather_url = (
                f"https://api.open-meteo.com/v1/forecast?"
                f"latitude={lats}&longitude={lons}"
                f"&hourly=wind_speed_10m,wind_gusts_10m,wind_direction_10m"
                f"&forecast_days=2&timezone=America%2FFortaleza"
            )

            with urllib.request.urlopen(marine_url) as res_m, urllib.request.urlopen(weather_url) as res_w:
                m_list = json.loads(res_m.read().decode())
                w_list = json.loads(res_w.read().decode())

            if isinstance(m_list, dict):
                m_list = [m_list]
                w_list = [w_list]

            for idx, pico in enumerate(lote):
                m_data = m_list[idx]["hourly"]
                w_data = w_list[idx]["hourly"]

                raw_tides = [v for v in m_data.get("sea_level_height_msl", []) if v is not None]
                min_tide = min(raw_tides) if raw_tides else 0.0

                for i, time_str in enumerate(m_data["time"]):
                    dt = make_aware(datetime.fromisoformat(time_str))
                    raw_val = m_data.get("sea_level_height_msl", [None])[i]
                    mare_norm = round((raw_val - min_tide) + 0.2, 2) if raw_val is not None else None

                    PrevisaoHoraria.objects.update_or_create(
                        pico=pico,
                        data_hora=dt,
                        defaults={
                            "onda_altura_m": m_data["wave_height"][i],
                            "onda_periodo_s": m_data["wave_period"][i],
                            "onda_direcao_graus": m_data["wave_direction"][i],
                            "vento_velocidade_kmh": w_data["wind_speed_10m"][i],
                            "vento_rajada_kmh": w_data["wind_gusts_10m"][i],
                            "vento_direcao_graus": w_data["wind_direction_10m"][i],
                            "mare_altura_m": mare_norm,
                        }
                    )
            self.stdout.write(self.style.SUCCESS(f"Lote {start + 1}..{start + len(lote)} sincronizado!"))
"""

# 4. monitor/views.py
views_code = """from django.shortcuts import render
from django.utils import timezone
from django.db.models import Q
from .models import Estado, Cidade, Pico, PrevisaoHoraria
from .services import calcular_score, graus_para_bussola

def calcular_potencia_kw(altura_m: float, periodo_s: int) -> float:
    return round(0.49 * (altura_m ** 2) * periodo_s, 1)

def classificar_potencia(kw: float) -> str:
    if kw >= 15:
        return "Muito Forte"
    elif kw >= 7:
        return "Boa Pressão"
    elif kw >= 3:
        return "Moderada"
    return "Fraca"

def dashboard(request):
    esporte = request.GET.get("esporte", "surf")
    estado_sigla = request.GET.get("estado", "CE")
    cidade_slug = request.GET.get("cidade", "")
    busca = request.GET.get("q", "").strip()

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

    agora = timezone.now()
    ranking = []

    for pico in picos:
        prev_atual = (
            PrevisaoHoraria.objects.filter(pico=pico, data_hora__gte=agora)
            .order_by("data_hora")
            .first()
        ) or PrevisaoHoraria.objects.filter(pico=pico).order_by("-data_hora").first()

        if prev_atual:
            avaliacao = calcular_score(prev_atual, esporte, pico.angulo_costa)
            
            serie = list(
                PrevisaoHoraria.objects.filter(pico=pico, data_hora__gte=prev_atual.data_hora)
                .order_by("data_hora")[:8]
            )

            onda_atual = float(prev_atual.onda_altura_m or 0)
            periodo_atual = prev_atual.onda_periodo_s or 0
            potencia_atual = calcular_potencia_kw(onda_atual, periodo_atual)
            mare_atual = float(prev_atual.mare_altura_m or 0)

            labels, ondas_lista, vento_lista, rajada_lista, potencia_lista, mare_lista, janelas_horarias = [], [], [], [], [], [], []

            for p in serie:
                h_str = timezone.localtime(p.data_hora).strftime("%Hh")
                alt = float(p.onda_altura_m or 0)
                per = p.onda_periodo_s or 0
                pot = calcular_potencia_kw(alt, per)
                mar = float(p.mare_altura_m or 0)
                av_hora = calcular_score(p, esporte, pico.angulo_costa)

                labels.append(h_str)
                ondas_lista.append(alt)
                vento_lista.append(float(p.vento_velocidade_kmh or 0))
                rajada_lista.append(float(p.vento_rajada_kmh or 0))
                potencia_lista.append(pot)
                mare_lista.append(mar)
                janelas_horarias.append({
                    "hora": h_str,
                    "score": av_hora["score"],
                    "status": av_hora["status"],
                })

            mare_tendencia = ("Enchendo ↑" if mare_lista[1] >= mare_lista[0] else "Secando ↓") if len(mare_lista) >= 2 else "Estável"

            ranking.append({
                "id": pico.id,
                "nome": pico.nome,
                "cidade": f"{pico.cidade.nome}/{pico.cidade.estado.sigla}",
                "score": avaliacao["score"],
                "status": avaliacao["status"],
                "veredito": avaliacao["veredito"],
                "resumo": avaliacao["resumo"],
                "tipo_vento": avaliacao["tipo_vento"],
                "termo_tecnico": avaliacao["termo_tecnico"],
                "positivos": avaliacao["positivos"],
                "negativos": avaliacao["negativos"],
                "alertas": avaliacao["alertas"],
                "onda_atual": onda_atual,
                "onda_bussola": graus_para_bussola(prev_atual.onda_direcao_graus),
                "periodo_atual": periodo_atual,
                "vento_atual": float(prev_atual.vento_velocidade_kmh or 0),
                "vento_bussola": graus_para_bussola(prev_atual.vento_direcao_graus),
                "rajada_atual": float(prev_atual.vento_rajada_kmh or 0),
                "potencia_atual": potencia_atual,
                "potencia_status": classificar_potencia(potencia_atual),
                "mare_atual": mare_atual,
                "mare_tendencia": mare_tendencia,
                "atualizado_em": timezone.localtime(prev_atual.atualizado_em).strftime("%d/%m %H:%M"),
                "janelas": janelas_horarias,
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
    top5 = ranking[:5]

    contexto = {
        "esporte": esporte,
        "estados": estados,
        "estado_atual": estado_atual,
        "cidades": cidades,
        "cidade_atual": cidade_atual,
        "busca": busca,
        "top5": top5,
    }
    return render(request, "monitor/dashboard.html", contexto)
"""

# 5. templates/monitor/dashboard.html (Decisão imediata, Alertas, Melhor Horário, Explicação do Score + 4 Painéis)
html_code = """{% load static %}
<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MaréCerta — Inteligência Marítima</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
</head>
<body class="bg-slate-50 text-slate-800 font-sans antialiased">

  <!-- Cabeçalho & Navegação -->
  <header class="bg-white border-b border-slate-200 sticky top-0 z-20">
    <div class="max-w-7xl mx-auto px-4 py-3.5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
      <div>
        <div class="flex items-center gap-2">
          <span class="text-2xl">🌊</span>
          <span class="font-bold text-xl tracking-tight text-slate-900">MaréCerta</span>
        </div>
        <p class="text-[11px] text-slate-400">O mar tem condições. Você tem a informação.</p>
      </div>

      <!-- Seletor de Modalidade -->
      <nav class="flex flex-wrap gap-2">
        <a href="?esporte=surf&estado={{ estado_atual.sigla }}&cidade={{ cidade_atual.slug }}"
           class="px-4 py-1.5 rounded-full text-sm font-medium transition {% if esporte == 'surf' %}bg-sky-600 text-white shadow-sm{% else %}bg-slate-100 text-slate-600 hover:bg-slate-200{% endif %}">
           🏄 Surf
        </a>
        <a href="?esporte=kite&estado={{ estado_atual.sigla }}&cidade={{ cidade_atual.slug }}"
           class="px-4 py-1.5 rounded-full text-sm font-medium transition {% if esporte == 'kite' %}bg-sky-600 text-white shadow-sm{% else %}bg-slate-100 text-slate-600 hover:bg-slate-200{% endif %}">
           🪁 Kitesurf
        </a>
        <a href="?esporte=natacao&estado={{ estado_atual.sigla }}&cidade={{ cidade_atual.slug }}"
           class="px-4 py-1.5 rounded-full text-sm font-medium transition {% if esporte == 'natacao' %}bg-sky-600 text-white shadow-sm{% else %}bg-slate-100 text-slate-600 hover:bg-slate-200{% endif %}">
           🏊 Natação / SUP
        </a>
      </nav>

      <!-- Busca Inteligente + Filtro Estado/Cidade -->
      <form method="get" class="flex flex-wrap gap-2">
        <input type="hidden" name="esporte" value="{{ esporte }}" />
        <input type="text" name="q" value="{{ busca }}" placeholder="Buscar praia ou cidade..."
               class="bg-slate-100 border-0 rounded-lg px-3 py-1.5 text-sm text-slate-700 placeholder-slate-400 focus:ring-2 focus:ring-sky-500 outline-none" />
        <select name="estado" onchange="this.form.submit()" class="bg-slate-100 border-0 rounded-lg px-3 py-1.5 text-sm font-medium text-slate-700">
          {% for est in estados %}
            <option value="{{ est.sigla }}" {% if est == estado_atual %}selected{% endif %}>{{ est.sigla }} - {{ est.nome }}</option>
          {% endfor %}
        </select>
        <select name="cidade" onchange="this.form.submit()" class="bg-slate-100 border-0 rounded-lg px-3 py-1.5 text-sm font-medium text-slate-700">
          <option value="">Todas as cidades</option>
          {% for cid in cidades %}
            <option value="{{ cid.slug }}" {% if cid == cidade_atual %}selected{% endif %}>{{ cid.nome }}</option>
          {% endfor %}
        </select>
      </form>
    </div>
  </header>

  <main class="max-w-7xl mx-auto px-4 py-6 space-y-6">

    {% if top5 %}
    <!-- Banner de Tomada de Decisão + Alertas de Segurança -->
    <section class="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <div class="lg:col-span-2 bg-white rounded-2xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-sky-600">Vale a pena ir ao mar agora?</span>
          <h1 class="text-xl md:text-2xl font-bold text-slate-900 mt-1" id="decisao-titulo">
            {{ top5.0.nome }} ({{ top5.0.cidade }}) — {{ top5.0.veredito }}
          </h1>
          <p class="text-xs text-slate-400 mt-1" id="fonte-atualizacao">
            Fonte: Open-Meteo Marine & Weather • Atualizado em {{ top5.0.atualizado_em }}
          </p>
        </div>

        <!-- Janelas Horárias do Dia -->
        <div class="mt-4 pt-3 border-t border-slate-100">
          <span class="text-[11px] font-bold uppercase tracking-wider text-slate-500 block mb-2">Janelas horárias para {{ esporte|title }}</span>
          <div id="janelas-horarias" class="flex flex-wrap gap-2"></div>
        </div>
      </div>

      <!-- Central de Alertas de Segurança -->
      <div class="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-amber-600">Segurança Marítima</span>
          <div id="box-alertas" class="mt-2 space-y-2"></div>
        </div>
        <p class="text-[11px] text-slate-400 mt-3">
          Qualidade esportiva e segurança são avaliadas separadamente.
        </p>
      </div>
    </section>
    {% endif %}

    <!-- Ranking Top 5 -->
    <section>
      <div class="mb-3 flex items-center justify-between">
        <div>
          <h2 class="text-lg font-bold text-slate-900">Top 5 Picos para {{ esporte|title }} agora</h2>
          <p class="text-xs text-slate-500">Clique em um pico para abrir a previsão completa e o detalhamento da pontuação</p>
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {% for pico in top5 %}
          <div data-index="{{ forloop.counter0 }}"
               id="card-pico-{{ forloop.counter0 }}"
               class="pico-card cursor-pointer rounded-xl p-4 border transition {% if forloop.first %}bg-sky-50 border-sky-300 ring-1 ring-sky-300{% else %}bg-white border-slate-200 hover:border-sky-300{% endif %}">
            <div class="flex items-center justify-between mb-2">
              <span class="text-xs font-bold px-2 py-0.5 rounded bg-slate-900 text-white">#{{ forloop.counter }}</span>
              <span class="text-sm font-bold text-emerald-600">{{ pico.score }}/10</span>
            </div>
            <h3 class="font-bold text-slate-900 text-sm">{{ pico.nome }}</h3>
            <p class="text-[11px] text-slate-400 mb-1">{{ pico.cidade }}</p>
            <p class="text-xs text-slate-600 font-medium">{{ pico.resumo }}</p>
          </div>
        {% empty %}
          <p class="text-sm text-slate-500 col-span-5 bg-white p-4 rounded-xl border border-slate-200">
            Nenhum pico encontrado para este filtro. Tente limpar a busca ou selecionar outro estado.
          </p>
        {% endfor %}
      </div>
    </section>

    <!-- Painel Detalhado + Explicação do Score + 4 Gráficos -->
    {% if top5 %}
    <section class="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-6">
      <div class="flex flex-col md:flex-row md:items-center justify-between border-b border-slate-100 pb-4 gap-3">
        <div>
          <span class="text-xs font-semibold uppercase tracking-wider text-sky-600">Análise Detalhada do Pico</span>
          <h2 class="text-2xl font-bold text-slate-900" id="detalhe-nome">{{ top5.0.nome }}</h2>
        </div>

        <div class="flex items-center gap-2">
          <div id="detalhe-badge" class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-emerald-50 text-emerald-700 text-sm font-semibold">
            ● {{ top5.0.status }} ({{ top5.0.score }}/10)
          </div>
          <button type="button" onclick="document.getElementById('painel-explicacao-score').classList.toggle('hidden')"
                  class="px-3 py-1.5 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold transition">
            ℹ️ Como calculamos esta nota?
          </button>
        </div>
      </div>

      <!-- Explicação Transparente do Score -->
      <div id="painel-explicacao-score" class="bg-slate-50 rounded-xl p-4 border border-slate-200 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
        <div>
          <span class="font-bold text-emerald-700 block mb-1">✓ Fatores que elevaram a nota:</span>
          <ul id="lista-positivos" class="list-disc list-inside text-slate-600 space-y-1"></ul>
        </div>
        <div>
          <span class="font-bold text-amber-700 block mb-1">! Pontos de atenção / penalidades:</span>
          <ul id="lista-negativos" class="list-disc list-inside text-slate-600 space-y-1"></ul>
        </div>
      </div>

      <!-- 4 Gráficos com Escala Térmica + Rankings Horários -->
      <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
        
        <!-- 1. Altura das Ondas -->
        <div class="bg-slate-50 rounded-xl p-4 border border-slate-100 flex flex-col justify-between">
          <div>
            <div class="flex justify-between items-baseline mb-1">
              <h3 class="font-semibold text-slate-800 text-sm">Altura das Ondas</h3>
              <span class="text-[11px] font-medium px-2 py-0.5 rounded bg-sky-100 text-sky-800" id="detalhe-periodo">Período: {{ top5.0.periodo_atual }}s</span>
            </div>
            <p class="text-2xl font-bold text-slate-900 mb-3">
              <span id="detalhe-onda">{{ top5.0.onda_atual }}m</span>
              <span class="text-xs font-semibold text-sky-700 ml-1" id="detalhe-onda-dir">({{ top5.0.onda_bussola }})</span>
            </p>
            <canvas id="waveChart" height="150"></canvas>
            <p class="text-[11px] text-slate-500 mt-3 leading-relaxed">
              <span class="inline-block w-2 h-2 rounded-full bg-sky-400 mr-1"></span>Calmo (&lt;0.8m) •
              <span class="inline-block w-2 h-2 rounded-full bg-blue-900 mx-1"></span>Pesado (&gt;1.5m)
            </p>
          </div>
          <div class="mt-4 pt-3 border-t border-slate-200">
            <h4 class="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-2">Maiores ondas por hora</h4>
            <div id="ranking-ondas" class="space-y-1.5 text-xs"></div>
          </div>
        </div>

        <!-- 2. Vento e Rajadas -->
        <div class="bg-slate-50 rounded-xl p-4 border border-slate-100 flex flex-col justify-between">
          <div>
            <div class="flex justify-between items-baseline mb-1">
              <h3 class="font-semibold text-slate-800 text-sm">Vento e Rajadas</h3>
              <span class="text-[11px] font-medium px-2 py-0.5 rounded bg-emerald-100 text-emerald-800" id="detalhe-tipo-vento">{{ top5.0.tipo_vento }} ({{ top5.0.termo_tecnico }})</span>
            </div>
            <p class="text-2xl font-bold text-slate-900 mb-3" id="detalhe-vento">
              {{ top5.0.vento_atual }} km/h <span class="text-xs font-normal text-slate-500">(Raj. {{ top5.0.rajada_atual }})</span>
            </p>
            <canvas id="windChart" height="150"></canvas>
            <p class="text-[11px] text-slate-500 mt-3 leading-relaxed">
              <span class="inline-block w-2 h-2 rounded-full bg-emerald-500 mr-1"></span>Leve •
              <span class="inline-block w-2 h-2 rounded-full bg-amber-500 mx-1"></span>Moderado •
              <span class="inline-block w-2 h-2 rounded-full bg-red-600 mx-1"></span>Forte
            </p>
          </div>
          <div class="mt-4 pt-3 border-t border-slate-200">
            <h4 class="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-2">Ventos mais fortes por hora</h4>
            <div id="ranking-vento" class="space-y-1.5 text-xs"></div>
          </div>
        </div>

        <!-- 3. Potência das Ondas -->
        <div class="bg-slate-50 rounded-xl p-4 border border-slate-100 flex flex-col justify-between">
          <div>
            <div class="flex justify-between items-baseline mb-1">
              <h3 class="font-semibold text-slate-800 text-sm">Potência da Onda</h3>
              <span class="text-[11px] font-medium px-2 py-0.5 rounded bg-orange-100 text-orange-800" id="detalhe-potencia-status">{{ top5.0.potencia_status }}</span>
            </div>
            <p class="text-2xl font-bold text-slate-900 mb-3" id="detalhe-potencia">{{ top5.0.potencia_atual }} <span class="text-sm font-normal text-slate-500">kW/m</span></p>
            <canvas id="powerChart" height="150"></canvas>
            <p class="text-[11px] text-slate-500 mt-3 leading-relaxed">
              <span class="inline-block w-2 h-2 rounded-full bg-yellow-500 mr-1"></span>Fraca •
              <span class="inline-block w-2 h-2 rounded-full bg-orange-500 mx-1"></span>Média •
              <span class="inline-block w-2 h-2 rounded-full bg-red-600 mx-1"></span>Forte (&gt;7)
            </p>
          </div>
          <div class="mt-4 pt-3 border-t border-slate-200">
            <h4 class="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-2">Maior potência por hora</h4>
            <div id="ranking-potencia" class="space-y-1.5 text-xs"></div>
          </div>
        </div>

        <!-- 4. Tábua de Marés -->
        <div class="bg-slate-50 rounded-xl p-4 border border-slate-100 flex flex-col justify-between">
          <div>
            <div class="flex justify-between items-baseline mb-1">
              <h3 class="font-semibold text-slate-800 text-sm">Tábua de Marés</h3>
              <span class="text-[11px] font-medium px-2 py-0.5 rounded bg-indigo-100 text-indigo-800" id="detalhe-mare-tendencia">{{ top5.0.mare_tendencia }}</span>
            </div>
            <p class="text-2xl font-bold text-slate-900 mb-3" id="detalhe-mare">{{ top5.0.mare_atual }}m</p>
            <canvas id="tideChart" height="150"></canvas>
            <p class="text-[11px] text-slate-500 mt-3 leading-relaxed">
              <span class="inline-block w-2 h-2 rounded-full bg-teal-500 mr-1"></span>Seca (&lt;0.8m) •
              <span class="inline-block w-2 h-2 rounded-full bg-indigo-600 mx-1"></span>Cheia (&gt;1.6m)
            </p>
          </div>
          <div class="mt-4 pt-3 border-t border-slate-200">
            <h4 class="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-2">Marés mais altas por hora</h4>
            <div id="ranking-mare" class="space-y-1.5 text-xs"></div>
          </div>
        </div>

      </div>
    </section>
    {% endif %}

  </main>

  {{ top5|json_script:"top5-data" }}
  <script>
    const TOP5_DATA = JSON.parse(document.getElementById("top5-data").textContent);
  </script>
  <script src="{% static 'js/charts.js' %}"></script>
</body>
</html>
"""

# 6. static/js/charts.js
js_code = """let waveChartInstance = null;
let windChartInstance = null;
let powerChartInstance = null;
let tideChartInstance = null;

function corOnda(m) {
  if (m >= 1.8) return "#1e3a8a";
  if (m >= 1.2) return "#0369a1";
  if (m >= 0.8) return "#0284c7";
  return "#38bdf8";
}

function corVento(kmh) {
  if (kmh >= 28) return "#dc2626";
  if (kmh >= 20) return "#f59e0b";
  return "#10b981";
}

function corPotencia(kw) {
  if (kw >= 12) return "#b91c1c";
  if (kw >= 7) return "#dc2626";
  if (kw >= 4) return "#f97316";
  return "#eab308";
}

function corMare(m) {
  if (m >= 1.8) return "#3730a3";
  if (m >= 1.1) return "#4f46e5";
  return "#14b8a6";
}

function criarDegrade(ctx, chartArea, cores) {
  const gradient = ctx.createLinearGradient(0, chartArea.bottom, 0, chartArea.top);
  gradient.addColorStop(0, cores[0]);
  gradient.addColorStop(0.5, cores[1]);
  gradient.addColorStop(1, cores[2]);
  return gradient;
}

function renderizarRankingHorario(elementId, labels, valores, unidade, fnCor) {
  const container = document.getElementById(elementId);
  if (!container) return;

  const itens = labels.map((hora, idx) => ({
    hora,
    valor: Number(valores[idx] || 0)
  }));

  itens.sort((a, b) => b.valor - a.valor);
  const maxValor = itens.length > 0 && itens[0].valor > 0 ? itens[0].valor : 1;

  container.innerHTML = itens.map((item, pos) => {
    const larguraPct = Math.round((item.valor / maxValor) * 100);
    const isTop = pos === 0;
    const corHex = fnCor(item.valor);

    return `
      <div class="flex items-center justify-between gap-2 py-0.5">
        <span class="w-8 font-semibold ${isTop ? 'text-slate-900' : 'text-slate-500'}">${item.hora}</span>
        <div class="flex-1 bg-slate-200/70 rounded-full h-2 overflow-hidden">
          <div class="h-2 rounded-full transition-all duration-300" style="width: ${larguraPct}%; background-color: ${corHex};"></div>
        </div>
        <span class="w-16 text-right font-bold" style="color: ${isTop ? corHex : '#475569'};">
          ${item.valor.toFixed(1)} ${unidade}
        </span>
      </div>
    `;
  }).join("");
}

function renderizarMetadadosPico(pico) {
  // Atualiza Decisão, Janelas Horárias, Alertas e Explicação do Score
  document.getElementById("decisao-titulo").innerText = `${pico.nome} (${pico.cidade}) — ${pico.veredito}`;
  document.getElementById("fonte-atualizacao").innerText = `Fonte: Open-Meteo Marine & Weather • Atualizado em ${pico.atualizado_em}`;

  const janelasEl = document.getElementById("janelas-horarias");
  if (janelasEl && pico.janelas) {
    janelasEl.innerHTML = pico.janelas.map(j => {
      const corBadge = j.status === "Favorável"
        ? "bg-emerald-50 text-emerald-700 border-emerald-200"
        : (j.status === "Intermediário" ? "bg-amber-50 text-amber-700 border-amber-200" : "bg-slate-100 text-slate-600 border-slate-200");
      return `<span class="px-2.5 py-1 rounded-lg border text-xs font-semibold ${corBadge}">${j.hora}: ${j.status} (${j.score})</span>`;
    }).join("");
  }

  const alertasEl = document.getElementById("box-alertas");
  if (alertasEl) {
    if (!pico.alertas || pico.alertas.length === 0) {
      alertasEl.innerHTML = `<div class="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-medium">✓ Nenhum alerta severo ativo para este pico no momento.</div>`;
    } else {
      alertasEl.innerHTML = pico.alertas.map(a => {
        const estilo = a.nivel === "perigo" ? "bg-red-50 border-red-200 text-red-800" : "bg-amber-50 border-amber-200 text-amber-800";
        return `<div class="p-3 rounded-xl border text-xs ${estilo}"><strong class="block">${a.titulo}</strong><span>${a.descricao}</span></div>`;
      }).join("");
    }
  }

  const posEl = document.getElementById("lista-positivos");
  if (posEl) {
    posEl.innerHTML = (pico.positivos && pico.positivos.length > 0)
      ? pico.positivos.map(item => `<li>${item}</li>`).join("")
      : "<li>Condições neutras dentro da média.</li>";
  }

  const negEl = document.getElementById("lista-negativos");
  if (negEl) {
    negEl.innerHTML = (pico.negativos && pico.negativos.length > 0)
      ? pico.negativos.map(item => `<li>${item}</li>`).join("")
      : "<li>Nenhuma penalidade crítica identificada.</li>";
  }
}

function renderizarGraficos(pico) {
  if (!pico) return;
  renderizarMetadadosPico(pico);

  const baseOptions = {
    responsive: true,
    plugins: {
      legend: {
        display: true,
        position: "bottom",
        labels: { boxWidth: 10, font: { size: 10 } }
      }
    },
    scales: {
      x: { grid: { display: false }, ticks: { font: { size: 10 } } },
      y: { beginAtZero: true, border: { display: false }, ticks: { font: { size: 10 } } }
    }
  };

  if (waveChartInstance) waveChartInstance.destroy();
  if (windChartInstance) windChartInstance.destroy();
  if (powerChartInstance) powerChartInstance.destroy();
  if (tideChartInstance) tideChartInstance.destroy();

  const ctxWave = document.getElementById("waveChart");
  if (ctxWave) {
    waveChartInstance = new Chart(ctxWave, {
      type: "line",
      data: {
        labels: pico.grafico.labels,
        datasets: [{
          label: "Altura (m)",
          data: pico.grafico.ondas,
          borderColor: "#0284c7",
          borderWidth: 2.5,
          pointBackgroundColor: pico.grafico.ondas.map(corOnda),
          pointBorderColor: "#ffffff",
          pointRadius: 4.5,
          fill: true,
          backgroundColor: (c) => c.chart.chartArea ? criarDegrade(c.chart.ctx, c.chart.chartArea, ["rgba(56,189,248,0.08)", "rgba(2,132,199,0.25)", "rgba(30,58,138,0.45)"]) : "rgba(2,132,199,0.15)",
          tension: 0.4
        }]
      },
      options: { ...baseOptions, scales: { ...baseOptions.scales, y: { ...baseOptions.scales.y, suggestedMax: 2.2 } } }
    });
  }

  const ctxWind = document.getElementById("windChart");
  if (ctxWind) {
    windChartInstance = new Chart(ctxWind, {
      type: "line",
      data: {
        labels: pico.grafico.labels,
        datasets: [
          {
            label: "Médio (km/h)",
            data: pico.grafico.vento,
            borderColor: "#10b981",
            borderWidth: 2.5,
            pointBackgroundColor: pico.grafico.vento.map(corVento),
            pointBorderColor: "#ffffff",
            pointRadius: 4.5,
            tension: 0.4
          },
          {
            label: "Rajadas",
            data: pico.grafico.rajada,
            borderColor: "#f59e0b",
            borderWidth: 2,
            borderDash: [4, 4],
            pointBackgroundColor: "#f59e0b",
            pointRadius: 3,
            tension: 0.4
          }
        ]
      },
      options: { ...baseOptions, scales: { ...baseOptions.scales, y: { ...baseOptions.scales.y, suggestedMax: 45 } } }
    });
  }

  const ctxPower = document.getElementById("powerChart");
  if (ctxPower) {
    powerChartInstance = new Chart(ctxPower, {
      type: "line",
      data: {
        labels: pico.grafico.labels,
        datasets: [{
          label: "Potência (kW/m)",
          data: pico.grafico.potencia,
          borderColor: "#ea580c",
          borderWidth: 2.5,
          pointBackgroundColor: pico.grafico.potencia.map(corPotencia),
          pointBorderColor: "#ffffff",
          pointRadius: 4.5,
          fill: true,
          backgroundColor: (c) => c.chart.chartArea ? criarDegrade(c.chart.ctx, c.chart.chartArea, ["rgba(234,179,8,0.10)", "rgba(249,115,22,0.28)", "rgba(220,38,38,0.50)"]) : "rgba(234,88,12,0.15)",
          tension: 0.4
        }]
      },
      options: { ...baseOptions, scales: { ...baseOptions.scales, y: { ...baseOptions.scales.y, suggestedMax: 12 } } }
    });
  }

  const ctxTide = document.getElementById("tideChart");
  if (ctxTide) {
    tideChartInstance = new Chart(ctxTide, {
      type: "line",
      data: {
        labels: pico.grafico.labels,
        datasets: [{
          label: "Nível (m)",
          data: pico.grafico.mare,
          borderColor: "#4f46e5",
          borderWidth: 2.5,
          pointBackgroundColor: pico.grafico.mare.map(corMare),
          pointBorderColor: "#ffffff",
          pointRadius: 4.5,
          fill: true,
          backgroundColor: (c) => c.chart.chartArea ? criarDegrade(c.chart.ctx, c.chart.chartArea, ["rgba(20,184,166,0.08)", "rgba(79,70,229,0.25)", "rgba(55,48,163,0.45)"]) : "rgba(79,70,229,0.15)",
          tension: 0.45
        }]
      },
      options: { ...baseOptions, scales: { ...baseOptions.scales, y: { ...baseOptions.scales.y, suggestedMax: 2.8 } } }
    });
  }

  renderizarRankingHorario("ranking-ondas", pico.grafico.labels, pico.grafico.ondas, "m", corOnda);
  renderizarRankingHorario("ranking-vento", pico.grafico.labels, pico.grafico.vento, "km/h", corVento);
  renderizarRankingHorario("ranking-potencia", pico.grafico.labels, pico.grafico.potencia, "kW/m", corPotencia);
  renderizarRankingHorario("ranking-mare", pico.grafico.labels, pico.grafico.mare, "m", corMare);
}

function selecionarPico(index) {
  const pico = TOP5_DATA[index];
  if (!pico) return;

  document.querySelectorAll(".pico-card").forEach((card, i) => {
    card.className = i === index
      ? "pico-card cursor-pointer rounded-xl p-4 border transition bg-sky-50 border-sky-300 ring-1 ring-sky-300"
      : "pico-card cursor-pointer rounded-xl p-4 border transition bg-white border-slate-200 hover:border-sky-300";
  });

  document.getElementById("detalhe-nome").innerText = pico.nome;
  document.getElementById("detalhe-badge").innerText = `● ${pico.status} (${pico.score}/10)`;
  document.getElementById("detalhe-periodo").innerText = `Período: ${pico.periodo_atual}s`;
  document.getElementById("detalhe-onda").innerText = `${pico.onda_atual}m`;
  document.getElementById("detalhe-onda-dir").innerText = `(${pico.onda_bussola})`;
  document.getElementById("detalhe-tipo-vento").innerText = `${pico.tipo_vento} (${pico.termo_tecnico})`;
  document.getElementById("detalhe-vento").innerHTML = `${pico.vento_atual} km/h <span class="text-xs font-normal text-slate-500">(Raj. ${pico.rajada_atual})</span>`;
  document.getElementById("detalhe-potencia-status").innerText = pico.potencia_status;
  document.getElementById("detalhe-potencia").innerHTML = `${pico.potencia_atual} <span class="text-sm font-normal text-slate-500">kW/m</span>`;
  document.getElementById("detalhe-mare-tendencia").innerText = pico.mare_tendencia;
  document.getElementById("detalhe-mare").innerText = `${pico.mare_atual}m`;

  renderizarGraficos(pico);
}

if (typeof TOP5_DATA !== "undefined" && TOP5_DATA.length > 0) {
  renderizarGraficos(TOP5_DATA[0]);
}

document.querySelectorAll(".pico-card").forEach((card) => {
  card.addEventListener("click", () => {
    selecionarPico(Number(card.dataset.index));
  });
});
"""

(MONITOR_DIR / "models.py").write_text(models_code, encoding="utf-8")
(SERVICES_DIR / "__init__.py").write_text(services_code, encoding="utf-8")
(MGMT_CMD_DIR / "atualizar_previsoes.py").write_text(cmd_code, encoding="utf-8")
(MONITOR_DIR / "views.py").write_text(views_code, encoding="utf-8")
(TEMPLATES_DIR / "dashboard.html").write_text(html_code, encoding="utf-8")
(STATIC_JS_DIR / "charts.js").write_text(js_code, encoding="utf-8")

print("✅ Fase 1 aplicada: Catálogo Nacional, Tábua de Marés, Alertas de Segurança e Score Explicável!")