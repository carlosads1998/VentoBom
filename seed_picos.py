import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.utils.text import slugify
from monitor.models import Estado, Cidade, Pico

PICOS_INICIAIS = [
    ("CE", "Ceará", "Fortaleza", "Ponte Metálica", -3.7192, -38.515, 20),
    ("CE", "Ceará", "Fortaleza", "Beira Mar (Náutico)", -3.7244, -38.4961, 15),
    ("CE", "Ceará", "Fortaleza", "Titanzinho", -3.7131, -38.4639, 45),
    ("CE", "Ceará", "Fortaleza", "Praia do Futuro", -3.7436, -38.4439, 65),
    ("CE", "Ceará", "Aquiraz", "Porto das Dunas", -3.8414, -38.3911, 60),
    ("CE", "Ceará", "Aquiraz", "Lagoa do Batoque", -3.9965, -38.2345, 130),
    ("CE", "Ceará", "Caucaia", "Cumbuco", -3.6269, -38.7242, 40),
    ("CE", "Ceará", "Caucaia", "Lagoa do Cauípe", -3.5758, -38.7654, 125),
    ("CE", "Ceará", "Caucaia", "Lagoa da Tabuba", -3.6062, -38.7168, 125),
    ("CE", "Ceará", "São Gonçalo do Amarante", "Lagoa do Taíba", -3.5134, -38.8992, 120),
    ("CE", "Ceará", "São Gonçalo do Amarante", "Praia da Taíba", -3.5032, -38.8875, 115),
    ("CE", "Ceará", "Paracuru", "Quebra Mar (Paracuru)", -3.4081, -39.0119, 35),
    ("CE", "Ceará", "Paracuru", "Lagoa do Quebra-Mar", -3.4018, -39.0125, 110),
    ("CE", "Ceará", "Trairi", "Lagoa do Guajiru (Flecheiras)", -3.2185, -39.2612, 110),
    ("CE", "Ceará", "Itarema", "Ilha do Guajiru (Flatwater)", -2.8856, -39.9082, 105),
    ("CE", "Ceará", "Cruz", "Praia do Preá", -2.8135, -40.4158, 100),
    ("CE", "Ceará", "Cruz", "Lagoa Azul (Jeri/Cruz)", -2.8492, -40.4315, 100),
    ("CE", "Ceará", "Jijoca de Jericoacoara", "Lagoa do Paraíso", -2.8931, -40.4522, 105),
    ("CE", "Ceará", "Fortim", "Pontal de Maceió (Foz Jaguaribe)", -4.4045, -37.7685, 135),
    ("RN", "Rio Grande do Norte", "Natal", "Ponta Negra", -5.8819, -35.1686, 75),
    ("RN", "Rio Grande do Norte", "Natal", "Praia de Areia Preta", -5.7925, -35.1842, 95),
    ("RN", "Rio Grande do Norte", "Natal", "Praia de Miami", -5.7885, -35.1858, 95),
    ("RN", "Rio Grande do Norte", "Natal", "Praia dos Artistas", -5.7848, -35.1872, 95),
    ("RN", "Rio Grande do Norte", "Natal", "Praia do Meio", -5.7802, -35.1895, 95),
    ("RN", "Rio Grande do Norte", "São Miguel do Gostoso", "Ponta do Santo Cristo", -5.1208, -35.6331, 40),
    ("RN", "Rio Grande do Norte", "São Miguel do Gostoso", "Lagoa do Cardeiro", -5.1235, -35.6378, 115),
    ("PI", "Piauí", "Cajueiro da Praia", "Barra Grande (Kite)", -2.9234, -41.4048, 95),
    ("CE", "Ceará", "Jijoca de Jericoacoara", "Praia Principal (Jeri)", -2.7928, -40.5142, 330),
    ("RN", "Rio Grande do Norte", "Tibau do Sul", "Praia da Pipa (Madeiro)", -6.2242, -35.0608, 45),
    ("PE", "Pernambuco", "Ipojuca", "Maracaípe", -8.5269, -35.0044, 110),
    ("PE", "Pernambuco", "Fernando de Noronha", "Cacimba do Padre", -3.8542, -32.4414, 320),
    ("AL", "Alagoas", "Marechal Deodoro", "Praia do Francês", -9.7689, -35.8414, 120),
    ("BA", "Bahia", "Salvador", "Stella Maris", -12.9442, -38.3347, 130),
    ("BA", "Bahia", "Itacaré", "Praia da Tiririca", -14.2797, -38.9864, 95),
    ("RJ", "Rio de Janeiro", "Rio de Janeiro", "Arpoador", -22.9897, -43.1922, 185),
    ("RJ", "Rio de Janeiro", "Rio de Janeiro", "Barra da Tijuca (Posto 5)", -23.0122, -43.3214, 175),
    ("RJ", "Rio de Janeiro", "Saquarema", "Praia de Itaúna", -22.9369, -42.495, 170),
    ("RJ", "Rio de Janeiro", "Arraial do Cabo", "Praia Grande", -22.9744, -42.0339, 210),
    ("SP", "São Paulo", "Ubatuba", "Itamambuca", -23.4014, -45.0061, 135),
    ("SP", "São Paulo", "São Sebastião", "Maresias", -23.7919, -45.5625, 195),
    ("SP", "São Paulo", "Guarujá", "Praia do Tombo", -24.0144, -46.2731, 170),
    ("SC", "Santa Catarina", "Florianópolis", "Praia Mole", -27.6033, -48.4328, 105),
    ("SC", "Santa Catarina", "Florianópolis", "Joaquina", -27.6289, -48.4486, 115),
    ("SC", "Santa Catarina", "Imbituba", "Praia do Rosa", -28.1258, -48.6369, 110),
    ("PR", "Paraná", "Matinhos", "Pico de Matinhos", -25.8236, -48.5328, 125),
    ("RS", "Rio Grande do Sul", "Torres", "Praia dos Molhes", -29.3278, -49.7186, 115),
    ("MA", "Maranhão", "Barreirinhas", "Atins", -2.5647, -42.7381, 45),
    ("PI", "Piauí", "Luís Correia", "Barra Grande", -2.9036, -41.4044, 30),
    ("PA", "Pará", "Salinópolis", "Praia do Atalaia", -0.5961, -47.3197, 25),
    ("CE", "Ceará", "Fortaleza", "Praia da Leste", -3.7168, -38.5455, 25),
    ("CE", "Ceará", "Fortaleza", "Praia de Iracema (Espigão)", -3.7195, -38.5132, 35),
    ("CE", "Ceará", "Fortaleza", "Praia do Meireles (Volta da Jurema)", -3.7248, -38.4925, 45),
    ("CE", "Ceará", "Fortaleza", "Praia do Mucuripe (Iate Clube)", -3.7145, -38.473, 50),
    ("CE", "Ceará", "Fortaleza", "Barra do Ceará", -3.6945, -38.5835, 20),
    ("CE", "Ceará", "Caucaia", "Praia do Icaraí", -3.671, -38.651, 35),
    ("CE", "Ceará", "Caucaia", "Praia de Tabuba", -3.642, -38.698, 40),
    ("CE", "Ceará", "Aquiraz", "Prainha (Aquiraz)", -3.9025, -38.348, 65),
    ("CE", "Ceará", "Aquiraz", "Praia do Presídio", -3.938, -38.312, 70),
    ("CE", "Ceará", "Cascavel", "Praia da Caponga", -4.0395, -38.1945, 65),
    ("CE", "Ceará", "Cascavel", "Praia de Águas Belas", -4.058, -38.172, 65),
    ("CE", "Ceará", "Beberibe", "Praia do Morro Branco", -4.1655, -38.0935, 60),
    ("CE", "Ceará", "Beberibe", "Praia das Fontes", -4.194, -38.067, 60),
    ("CE", "Ceará", "Aracati", "Canoa Quebrada", -4.5245, -37.6985, 55),
    ("CE", "Ceará", "Aracati", "Majorlândia", -4.558, -37.662, 60),
    ("CE", "Ceará", "Icapuí", "Ponta Grossa", -4.6335, -37.498, 45),
    ("CE", "Ceará", "Icapuí", "Praia de Peroba", -4.672, -37.412, 45),
    ("CE", "Ceará", "Camocim", "Barra dos Remédios", -2.878, -40.892, 25),
    ("CE", "Ceará", "Camocim", "Praia do Maceió", -2.856, -40.964, 25),

]

vistos = set()
for p in Pico.objects.order_by("id"):
    chave = (p.cidade_id, (p.nome or "").strip().lower())
    if chave in vistos:
        p.delete()
    else:
        vistos.add(chave)

for uf, nome_uf, nome_cid, nome_pico, lat, lon, ang in PICOS_INICIAIS:
    est, _ = Estado.objects.get_or_create(sigla=uf, defaults={"nome": nome_uf})
    cid, _ = Cidade.objects.get_or_create(estado=est, slug=slugify(nome_cid), defaults={"nome": nome_cid})
    pico_ex = Pico.objects.filter(cidade=cid, nome=nome_pico).first()
    if pico_ex:
        Pico.objects.filter(pk=pico_ex.pk).update(latitude=lat, longitude=lon, angulo_costa=ang, ativo=True)
    else:
        Pico.objects.create(cidade=cid, nome=nome_pico, latitude=lat, longitude=lon, angulo_costa=ang, ativo=True)

print(f"Seed sincronizado com {len(PICOS_INICIAIS)} picos ativos do banco local.")
