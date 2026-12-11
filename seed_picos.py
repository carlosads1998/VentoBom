import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.utils.text import slugify
from monitor.models import Estado, Cidade, Pico

PICOS_INICIAIS = [
    # Ceará - Praias e Lagoas
    ("CE", "Ceará", "Fortaleza", "Ponte Metálica", -3.7214, -38.5142, 95),
    ("CE", "Ceará", "Fortaleza", "Beira Mar (Náutico)", -3.7248, -38.4985, 95),
    ("CE", "Ceará", "Fortaleza", "Titanzinho", -3.7115, -38.4682, 85),
    ("CE", "Ceará", "Fortaleza", "Praia do Futuro", -3.7456, -38.4512, 90),
    ("CE", "Ceará", "Aquiraz", "Porto das Dunas", -3.8412, -38.3915, 110),
    ("CE", "Ceará", "Aquiraz", "Lagoa do Batoque", -3.9965, -38.2345, 130),
    ("CE", "Ceará", "Caucaia", "Cumbuco", -3.6285, -38.7312, 125),
    ("CE", "Ceará", "Caucaia", "Lagoa do Cauípe", -3.5758, -38.7654, 125),
    ("CE", "Ceará", "Caucaia", "Lagoa da Tabuba", -3.6062, -38.7168, 125),
    ("CE", "Ceará", "São Gonçalo do Amarante", "Lagoa do Taíba", -3.5134, -38.8992, 120),
    ("CE", "Ceará", "São Gonçalo do Amarante", "Praia da Taíba", -3.5032, -38.8875, 115),
    ("CE", "Ceará", "Paracuru", "Quebra Mar (Paracuru)", -3.3985, -39.0112, 110),
    ("CE", "Ceará", "Paracuru", "Lagoa do Quebra-Mar", -3.4018, -39.0125, 110),
    ("CE", "Ceará", "Trairi", "Lagoa do Guajiru (Flecheiras)", -3.2185, -39.2612, 110),
    ("CE", "Ceará", "Itarema", "Ilha do Guajiru (Flatwater)", -2.8856, -39.9082, 105),
    ("CE", "Ceará", "Cruz", "Praia do Preá", -2.8135, -40.4158, 100),
    ("CE", "Ceará", "Cruz", "Lagoa Azul (Jeri/Cruz)", -2.8492, -40.4315, 100),
    ("CE", "Ceará", "Jijoca de Jericoacoara", "Lagoa do Paraíso", -2.8931, -40.4522, 105),
    ("CE", "Ceará", "Fortim", "Pontal de Maceió (Foz Jaguaribe)", -4.4045, -37.7685, 135),
    # Rio Grande do Norte
    ("RN", "Rio Grande do Norte", "Natal", "Ponta Negra", -5.8842, -35.1645, 105),
    ("RN", "Rio Grande do Norte", "Natal", "Praia de Areia Preta", -5.7925, -35.1842, 95),
    ("RN", "Rio Grande do Norte", "Natal", "Praia de Miami", -5.7885, -35.1858, 95),
    ("RN", "Rio Grande do Norte", "Natal", "Praia dos Artistas", -5.7848, -35.1872, 95),
    ("RN", "Rio Grande do Norte", "Natal", "Praia do Meio", -5.7802, -35.1895, 95),
    ("RN", "Rio Grande do Norte", "São Miguel do Gostoso", "Ponta do Santo Cristo", -5.1189, -35.6312, 115),
    ("RN", "Rio Grande do Norte", "São Miguel do Gostoso", "Lagoa do Cardeiro", -5.1235, -35.6378, 115),
    # Piauí
    ("PI", "Piauí", "Cajueiro da Praia", "Barra Grande (Kite)", -2.9234, -41.4048, 95),
]


# Remove eventuais picos duplicados (mesma cidade e mesmo nome)
vistos = set()
for p in Pico.objects.order_by("id"):
    chave = (p.cidade_id, p.nome.strip().lower())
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

print(f"Seed concluído: {Pico.objects.count()} picos ativos.")
