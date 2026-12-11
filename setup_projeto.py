import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MONITOR_DIR = BASE_DIR / "monitor"
MGMT_CMD_DIR = MONITOR_DIR / "management" / "commands"

# Garante que as pastas existam
MGMT_CMD_DIR.mkdir(parents=True, exist_ok=True)
(MONITOR_DIR / "management" / "__init__.py").touch()
(MGMT_CMD_DIR / "__init__.py").touch()

# 1. monitor/models.py
models_code = """from django.db import models

class Estado(models.Model):
    sigla = models.CharField(max_length=2, unique=True)
    nome = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.nome} ({self.sigla})"

class Cidade(models.Model):
    estado = models.ForeignKey(Estado, on_delete=models.CASCADE, related_name="cidades")
    nome = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)

    class Meta:
        unique_together = ("estado", "slug")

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

    class Meta:
        unique_together = ("pico", "data_hora")
        ordering = ["data_hora"]
"""

# 2. monitor/services.py (Motor de Score por Esporte)
services_code = """def classificar_vento(angulo_costa: int, direcao_vento: int) -> str:
    if direcao_vento is None:
        return "Indefinido"
    diff = abs((direcao_vento - angulo_costa + 180) % 360 - 180)
    if diff >= 135:
        return "Terral"
    elif 45 < diff < 135:
        return "Cruzado"
    return "Maral"

def calcular_score(previsao, esporte: str, angulo_costa: int) -> dict:
    altura = float(previsao.onda_altura_m or 0)
    periodo = int(previsao.onda_periodo_s or 0)
    vento_kmh = float(previsao.vento_velocidade_kmh or 0)
    tipo_vento = classificar_vento(angulo_costa, previsao.vento_direcao_graus)
    nota = 5.0

    if esporte == "surf":
        if 0.8 <= altura <= 2.5:
            nota += 2.5
        elif altura < 0.5:
            nota -= 2.0
        if periodo >= 10:
            nota += 1.5
        if tipo_vento == "Terral" and vento_kmh <= 20:
            nota += 1.0
        elif tipo_vento == "Maral" and vento_kmh > 18:
            nota -= 2.5
        resumo = f"{altura:.1f}m ({periodo}s) • {tipo_vento}"

    elif esporte == "kite":
        vento_nos = vento_kmh / 1.852
        if 15 <= vento_nos <= 28:
            nota += 3.5
        elif vento_nos < 12:
            nota -= 3.0
        if tipo_vento in ["Cruzado", "Maral"]:
            nota += 1.5
        elif tipo_vento == "Terral":
            nota -= 3.0
        resumo = f"{vento_nos:.0f} nós • {tipo_vento}"

    elif esporte == "natacao":
        if altura <= 0.5 and vento_kmh <= 14:
            nota += 4.5
        else:
            nota -= 3.0
        resumo = f"Onda {altura:.1f}m • Vento {vento_kmh:.0f} km/h"

    else:
        resumo = f"{altura:.1f}m • {vento_kmh:.0f} km/h"

    nota_final = round(max(0.0, min(10.0, nota)), 1)
    status = "Excelente" if nota_final >= 8.5 else ("Bom" if nota_final >= 7.0 else "Regular")
    return {"score": nota_final, "status": status, "resumo": resumo, "tipo_vento": tipo_vento}
"""

# 3. Comando Django para popular picos iniciais e buscar dados reais da Open-Meteo
atualizar_cmd_code = """import urllib.request
import json
from datetime import datetime
from django.core.management.base import BaseCommand
from django.utils.timezone import make_aware
from monitor.models import Estado, Cidade, Pico, PrevisaoHoraria

class Command(BaseCommand):
    help = "Popula picos iniciais do Brasil e atualiza previsões reais via Open-Meteo"

    def handle(self, *args, **kwargs):
        # Cria base inicial (Fortaleza/CE como exemplo nacional)
        ce, _ = Estado.objects.get_or_create(sigla="CE", defaults={"nome": "Ceará"})
        fortaleza, _ = Cidade.objects.get_or_create(estado=ce, slug="fortaleza", defaults={"nome": "Fortaleza"})
        caucaia, _ = Cidade.objects.get_or_create(estado=ce, slug="caucaia", defaults={"nome": "Caucaia"})

        picos_iniciais = [
            (fortaleza, "Praia do Futuro", "praia-do-futuro", -3.7436, -38.4439, 65),
            (fortaleza, "Ponte Metálica", "ponte-metalica", -3.7192, -38.5150, 20),
            (fortaleza, "Beira Mar (Náutico)", "beira-mar-nautico", -3.7244, -38.4961, 15),
            (fortaleza, "Titanzinho", "titanzinho", -3.7131, -38.4639, 45),
            (caucaia, "Cumbuco", "cumbuco", -3.6269, -38.7242, 40),
        ]

        for cidade, nome, slug, lat, lon, angulo in picos_iniciais:
            Pico.objects.get_or_create(
                cidade=cidade,
                slug=slug,
                defaults={"nome": nome, "latitude": lat, "longitude": lon, "angulo_costa": angulo}
            )

        self.stdout.write("Buscando dados reais na Open-Meteo API...")
        for pico in Pico.objects.filter(ativo=True):
            marine_url = (
                f"https://marine-api.open-meteo.com/v1/marine?"
                f"latitude={pico.latitude}&longitude={pico.longitude}"
                f"&hourly=wave_height,wave_period,wave_direction&forecast_days=2&timezone=America%2FFortaleza"
            )
            weather_url = (
                f"https://api.open-meteo.com/v1/forecast?"
                f"latitude={pico.latitude}&longitude={pico.longitude}"
                f"&hourly=wind_speed_10m,wind_gusts_10m,wind_direction_10m&forecast_days=2&timezone=America%2FFortaleza"
            )

            with urllib.request.urlopen(marine_url) as res_m, urllib.request.urlopen(weather_url) as res_w:
                m_data = json.loads(res_m.read().decode())["hourly"]
                w_data = json.loads(res_w.read().decode())["hourly"]

            for i, time_str in enumerate(m_data["time"]):
                dt = make_aware(datetime.fromisoformat(time_str))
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
                    }
                )
            self.stdout.write(self.style.SUCCESS(f"Atualizado: {pico.nome}"))
"""

(MONITOR_DIR / "models.py").write_text(models_code, encoding="utf-8")
(MONITOR_DIR / "services.py").write_text(services_code, encoding="utf-8")
(MGMT_CMD_DIR / "atualizar_previsoes.py").write_text(atualizar_cmd_code, encoding="utf-8")

print("✅ Arquivos models.py, services.py e comando atualizar_previsoes.py criados com sucesso!")