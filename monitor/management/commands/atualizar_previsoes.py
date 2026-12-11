import urllib.request
import json
from datetime import datetime
from django.core.management.base import BaseCommand
from django.utils.timezone import make_aware
from monitor.models import Estado, Cidade, Pico, PrevisaoHoraria

CATALOGO_NACIONAL = [
    # CEARÁ
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Praia do Futuro", "praia-do-futuro", -3.7436, -38.4439, 65),
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Ponte Metálica", "ponte-metalica", -3.7192, -38.5150, 20),
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Beira Mar (Náutico)", "beira-mar-nautico", -3.7244, -38.4961, 15),
    ("CE", "Ceará", "Fortaleza", "fortaleza", "Titanzinho", "titanzinho", -3.7131, -38.4639, 45),
    ("CE", "Ceará", "Caucaia", "caucaia", "Cumbuco", "cumbuco", -3.6269, -38.7242, 40),
    ("CE", "Ceará", "Aquiraz", "aquiraz", "Porto das Dunas", "porto-das-dunas", -3.8414, -38.3911, 60),
    ("CE", "Ceará", "Paracuru", "paracuru", "Quebra Mar (Paracuru)", "quebra-mar-paracuru", -3.4081, -39.0119, 35),
    ("CE", "Ceará", "Jijoca de Jericoacoara", "jericoacoara", "Praia Principal (Jeri)", "praia-principal-jeri", -2.7928, -40.5142, 330),
    # RIO GRANDE DO NORTE
    ("RN", "Rio Grande do Norte", "Natal", "natal", "Ponta Negra", "ponta-negra", -5.8819, -35.1686, 75),
    ("RN", "Rio Grande do Norte", "Tibau do Sul", "tibau-do-sul", "Praia da Pipa (Madeiro)", "pipa-madeiro", -6.2242, -35.0608, 45),
    ("RN", "Rio Grande do Norte", "São Miguel do Gostoso", "sao-miguel-do-gostoso", "Ponta do Santo Cristo", "ponta-santo-cristo", -5.1208, -35.6331, 40),
    # PERNAMBUCO & ALAGOAS
    ("PE", "Pernambuco", "Ipojuca", "ipojuca", "Maracaípe", "maracaipe", -8.5269, -35.0044, 110),
    ("PE", "Pernambuco", "Fernando de Noronha", "fernando-de-noronha", "Cacimba do Padre", "cacimba-do-padre", -3.8542, -32.4414, 320),
    ("AL", "Alagoas", "Marechal Deodoro", "marechal-deodoro", "Praia do Francês", "praia-do-frances", -9.7689, -35.8414, 120),
    # BAHIA
    ("BA", "Bahia", "Salvador", "salvador", "Stella Maris", "stella-maris", -12.9442, -38.3347, 130),
    ("BA", "Bahia", "Itacaré", "itacare", "Praia da Tiririca", "praia-da-tiririca", -14.2797, -38.9864, 95),
    # RIO DE JANEIRO
    ("RJ", "Rio de Janeiro", "Rio de Janeiro", "rio-de-janeiro", "Arpoador", "arpoador", -22.9897, -43.1922, 185),
    ("RJ", "Rio de Janeiro", "Rio de Janeiro", "rio-de-janeiro", "Barra da Tijuca (Posto 5)", "barra-posto-5", -23.0122, -43.3214, 175),
    ("RJ", "Rio de Janeiro", "Saquarema", "saquarema", "Praia de Itaúna", "praia-de-itauna", -22.9369, -42.4950, 170),
    ("RJ", "Rio de Janeiro", "Arraial do Cabo", "arraial-do-cabo", "Praia Grande", "praia-grande-arraial", -22.9744, -42.0339, 210),
    # SÃO PAULO
    ("SP", "São Paulo", "Ubatuba", "ubatuba", "Itamambuca", "itamambuca", -23.4014, -45.0061, 135),
    ("SP", "São Paulo", "São Sebastião", "sao-sebastiao", "Maresias", "maresias", -23.7919, -45.5625, 195),
    ("SP", "São Paulo", "Guarujá", "guaruja", "Praia do Tombo", "praia-do-tombo", -24.0144, -46.2731, 170),
    # SANTA CATARINA & PARANÁ & RIO GRANDE DO SUL
    ("SC", "Santa Catarina", "Florianópolis", "florianopolis", "Praia Mole", "praia-mole", -27.6033, -48.4328, 105),
    ("SC", "Santa Catarina", "Florianópolis", "florianopolis", "Joaquina", "joaquina", -27.6289, -48.4486, 115),
    ("SC", "Santa Catarina", "Imbituba", "imbituba", "Praia do Rosa", "praia-do-rosa", -28.1258, -48.6369, 110),
    ("PR", "Paraná", "Matinhos", "matinhos", "Pico de Matinhos", "pico-de-matinhos", -25.8236, -48.5328, 125),
    ("RS", "Rio Grande do Sul", "Torres", "torres", "Praia dos Molhes", "praia-dos-molhes", -29.3278, -49.7186, 115),
    # NORTE & MEIO-NORTE
    ("MA", "Maranhão", "Barreirinhas", "barreirinhas", "Atins", "atins", -2.5647, -42.7381, 45),
    ("PI", "Piauí", "Luís Correia", "luis-correia", "Barra Grande", "barra-grande-pi", -2.9036, -41.4044, 30),
    ("PA", "Pará", "Salinópolis", "salinopolis", "Praia do Atalaia", "praia-do-atalaia", -0.5961, -47.3197, 25),
]

class Command(BaseCommand):
    help = "Popula catálogo nacional e atualiza ondas, vento e maré em lote via Open-Meteo"

    def handle(self, *args, **kwargs):
        self.stdout.write("Sincronizando catálogo nacional de estados, cidades e picos...")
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

        # Divide em lotes de 15 picos por requisição HTTP
        batch_size = 15
        for start in range(0, len(picos), batch_size):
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

            with urllib.request.urlopen(marine_url) as res_m, urllib.request.urlopen(weather_url) as res_w:
                m_list = json.loads(res_m.read().decode())
                w_list = json.loads(res_w.read().decode())

            if isinstance(m_list, dict):
                m_list = [m_list]
                w_list = [w_list]

            for idx, pico in enumerate(lote):
                m_data = m_list[idx]["hourly"]
                w_data = w_list[idx]["hourly"]

                # Normaliza sea_level_height_msl (relativo ao nível médio) para escala de praia (0.1m a ~2.5m)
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

        self.stdout.write(self.style.SUCCESS("Catálogo nacional atualizado com sucesso!"))
