import urllib.request
import urllib.error
import json
import time
from datetime import datetime, timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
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

def fetch_json_com_retry(url, tentativas=3):
    headers = {"User-Agent": "VentoBom/1.0 (https://ventobom.onrender.com)"}
    for tentativa in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as res:
                return json.loads(res.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and tentativa < tentativas - 1:
                time.sleep(15 * (tentativa + 1))
                continue
            raise

class Command(BaseCommand):
    help = "Popula catálogo nacional e atualiza ondas, vento e maré em lote via Open-Meteo"

    def handle(self, *args, **kwargs):
        for uf, est_nome, cid_nome, cid_slug, pico_nome, pico_slug, lat, lon, angulo in CATALOGO_NACIONAL:
            estado, _ = Estado.objects.get_or_create(sigla=uf, defaults={"nome": est_nome})
            cidade, _ = Cidade.objects.get_or_create(estado=estado, slug=cid_slug, defaults={"nome": cid_nome})
            pico_ex = Pico.objects.filter(cidade=cidade, nome=pico_nome).first()
            if pico_ex:
                Pico.objects.filter(pk=pico_ex.pk).update(
                    latitude=lat, longitude=lon, angulo_costa=angulo, ativo=True
                )
            else:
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

        limite_recente = timezone.now() - timedelta(hours=2)
        todos_picos = list(Pico.objects.filter(ativo=True).order_by("id"))
        picos = [
            p for p in todos_picos
            if not PrevisaoHoraria.objects.filter(pico=p, atualizado_em__gte=limite_recente).exists()
        ]

        if not picos:
            self.stdout.write(self.style.SUCCESS("Todos os picos já foram atualizados nas últimas 2 horas."))
            return

        batch_size = 10
        atualizados = 0

        for start in range(0, len(picos), batch_size):
            if start > 0:
                time.sleep(2.5)

            lote = picos[start:start + batch_size]
            lats = ",".join(str(p.latitude) for p in lote)
            lons = ",".join(str(p.longitude) for p in lote)

            marine_url = (
                f"https://marine-api.open-meteo.com/v1/marine?"
                f"latitude={lats}&longitude={lons}"
                f"&hourly=wave_height,wave_period,wave_direction,sea_level_height_msl"
                f"&forecast_days=7&timezone=America%2FFortaleza"
            )
            weather_url = (
                f"https://api.open-meteo.com/v1/forecast?"
                f"latitude={lats}&longitude={lons}"
                f"&hourly=wind_speed_10m,wind_gusts_10m,wind_direction_10m"
                f"&forecast_days=7&timezone=America%2FFortaleza"
            )

            try:
                m_list = fetch_json_com_retry(marine_url)
                time.sleep(1.0)
                w_list = fetch_json_com_retry(weather_url)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    self.stdout.write(self.style.WARNING(f"Rate limit 429 no lote {start + 1}..{start + len(lote)}; parando para continuar no próximo ciclo."))
                    break
                raise

            if isinstance(m_list, dict):
                m_list = [m_list]
                w_list = [w_list]

            objetos = []
            for idx, pico in enumerate(lote):
                m_data = m_list[idx].get("hourly", {})
                w_data = w_list[idx].get("hourly", {})
                times = w_data.get("time", [])

                raw_tides = [v for v in m_data.get("sea_level_height_msl", []) if v is not None]
                min_tide = min(raw_tides) if raw_tides else 0.0

                for i, time_str in enumerate(times):
                    dt = make_aware(datetime.fromisoformat(time_str))
                    raw_val = (m_data.get("sea_level_height_msl") or [None] * len(times))[i]
                    mare_norm = round((raw_val - min_tide) + 0.2, 2) if raw_val is not None else None

                    objetos.append(PrevisaoHoraria(
                        pico=pico,
                        data_hora=dt,
                        onda_altura_m=(m_data.get("wave_height") or [None] * len(times))[i],
                        onda_periodo_s=(m_data.get("wave_period") or [None] * len(times))[i],
                        onda_direcao_graus=(m_data.get("wave_direction") or [None] * len(times))[i],
                        vento_velocidade_kmh=(w_data.get("wind_speed_10m") or [None] * len(times))[i],
                        vento_rajada_kmh=(w_data.get("wind_gusts_10m") or [None] * len(times))[i],
                        vento_direcao_graus=(w_data.get("wind_direction_10m") or [None] * len(times))[i],
                        mare_altura_m=mare_norm,
                    ))

            PrevisaoHoraria.objects.bulk_create(
                objetos,
                update_conflicts=True,
                unique_fields=["pico", "data_hora"],
                update_fields=[
                    "onda_altura_m", "onda_periodo_s", "onda_direcao_graus",
                    "vento_velocidade_kmh", "vento_rajada_kmh", "vento_direcao_graus",
                    "mare_altura_m",
                ],
            )
            atualizados += len(lote)
            self.stdout.write(self.style.SUCCESS(f"Lote {start + 1}..{start + len(lote)} sincronizado ({atualizados}/{len(picos)})!"))
