from django.core.management.base import BaseCommand
from django.db import models
from django.utils.text import slugify
from monitor.models import Cidade, Estado, Pico

# (UF, Cidade, Pico, latitude, longitude, orientacao_graus)
PICOS_LISTA = [
    ("CE", "Fortaleza", "Praia do Futuro", -3.7275, -38.4742, 65),
    ("CE", "Fortaleza", "Titanzinho", -3.7208, -38.4597, 60),
    ("CE", "Fortaleza", "Icaraí (leste/capital)", -3.7130, -38.4950, 65),
    ("CE", "Caucaia", "Cumbuco", -3.6278, -38.7264, 45),
    ("CE", "Caucaia", "Icaraí", -3.6589, -38.6658, 45),
    ("CE", "Caucaia", "Lagoa do Cauípe", -3.6194, -38.7658, 45),
    ("CE", "São Gonçalo do Amarante", "Praia da Taíba", -3.5056, -38.8947, 45),
    ("CE", "São Gonçalo do Amarante", "Lagoa da Taíba", -3.5167, -38.9125, 45),
    ("CE", "Paracuru", "Praia de Paracuru", -3.4086, -39.0314, 45),
    ("CE", "Paracuru", "Lagoa do Banana", -3.4280, -39.0420, 45),
    ("CE", "Trairi", "Praia de Flecheiras", -3.2256, -39.2619, 30),
    ("CE", "Trairi", "Praia de Guajiru", -3.2378, -39.2261, 30),
    ("CE", "Itapipoca", "Praia da Baleia", -3.1444, -39.4422, 20),
    ("CE", "Amontada", "Praia de Icaraizinho de Amontada", -3.0289, -39.6347, 15),
    ("CE", "Amontada", "Praia de Moitas", -2.9964, -39.5892, 15),
    ("CE", "Itarema", "Ilha do Guajiru", -2.9114, -39.9278, 10),
    ("CE", "Acaraú", "Praia da Barrinha", -2.8150, -40.0680, 10),
    ("CE", "Cruz", "Praia do Preá", -2.8086, -40.3239, 10),
    ("CE", "Jijoca de Jericoacoara", "Praia de Jericoacoara", -2.7944, -40.5133, 10),
    ("CE", "Jijoca de Jericoacoara", "Lagoa do Paraíso", -2.8286, -40.4222, 10),
    ("CE", "Camocim", "Praia de Tatajuba", -2.8781, -40.6656, 15),
    ("CE", "Camocim", "Lagoa de Tatajuba", -2.8850, -40.6520, 15),
    ("CE", "Cascavel", "Praia de Parajuru", -4.1139, -38.2089, 75),
    ("CE", "Cascavel", "Lagoa do Uruaú", -4.2292, -38.1514, 75),
    ("CE", "Aracati", "Praia de Canoa Quebrada", -4.5256, -37.7114, 45),
    ("CE", "Fortim", "Praia de Fortim", -4.4556, -37.7819, 45),
    ("RN", "Tibau do Sul", "Praia da Pipa", -6.2289, -35.0278, 90),
    ("RN", "Tibau do Sul", "Lagoa de Guaraíras", -6.2150, -35.0750, 90),
    ("RN", "São Miguel do Gostoso", "Praia de São Miguel do Gostoso", -5.1256, -35.6358, 70),
    ("RN", "Galinhos", "Praia de Galinhos", -5.0956, -36.2739, 25),
    ("PB", "João Pessoa", "Praia de Cabo Branco", -7.1475, -34.7981, 95),
    ("PE", "Ipojuca", "Praia de Porto de Galinhas", -8.5042, -35.0028, 95),
    ("PE", "Tamandaré", "Praia de Tamandaré", -8.7586, -35.1031, 95),
    ("AL", "Maragogi", "Praia de Maragogi", -9.0122, -35.2225, 95),
    ("BA", "Maraú", "Praia de Barra Grande (Penha)", -13.8894, -38.9436, 95),
    ("PI", "Cajueiro da Praia", "Praia de Barra Grande", -2.9050, -41.4036, 10),
    ("MA", "Barreirinhas", "Praia de Atins", -2.5764, -42.7439, 10),
    ("CE", "Fortaleza", "Praia da Leste", -3.7135, -38.5450, 35),
]

NOMES_ESTADO = {
    "CE": "Ceará",
    "RN": "Rio Grande do Norte",
    "PB": "Paraíba",
    "PE": "Pernambuco",
    "AL": "Alagoas",
    "BA": "Bahia",
    "PI": "Piauí",
    "MA": "Maranhão",
}


def _fallback_obrigatorio(field):
    if field.choices:
        return field.choices[0][0]
    if isinstance(field, (models.IntegerField, models.FloatField, models.DecimalField)):
        return 0
    if isinstance(field, models.BooleanField):
        return False
    if isinstance(field, models.CharField):
        return ""
    return None


def _gerar_slug_unico(base_slug: str) -> str:
    slug = (base_slug or "pico")[:160]
    if not Pico.objects.filter(slug=slug).exists():
        return slug
    contador = 2
    while True:
        sufixo = f"-{contador}"
        candidato = f"{slug[:160 - len(sufixo)]}{sufixo}"
        if not Pico.objects.filter(slug=candidato).exists():
            return candidato
        contador += 1


class Command(BaseCommand):
    help = "Cadastra os picos, cidades e estados iniciais no banco de dados"

    def handle(self, *args, **options):
        estado_fields = {f.name: f for f in Estado._meta.fields}
        cidade_fields = {f.name: f for f in Cidade._meta.fields}
        pico_fields = {f.name: f for f in Pico._meta.fields}

        amb_choices = (
            [c[0] for c in (pico_fields["ambiente"].choices or [])]
            if "ambiente" in pico_fields
            else []
        )

        criados = 0
        for uf, cidade_nome, pico_nome, lat, lon, orientacao in PICOS_LISTA:
            estado_defaults = {}
            if "nome" in estado_fields:
                estado_defaults["nome"] = NOMES_ESTADO.get(uf, uf)
            estado, _ = Estado.objects.get_or_create(sigla=uf, defaults=estado_defaults)

            cidade_lookup = {"nome": cidade_nome}
            cidade_defaults = {}
            if "estado" in cidade_fields:
                cidade_lookup["estado"] = estado
            if "uf" in cidade_fields:
                cidade_defaults["uf"] = uf
            cidade = Cidade.objects.filter(**cidade_lookup).order_by("id").first()
            if cidade is None:
                cidade = Cidade.objects.create(**cidade_lookup, **cidade_defaults)

            pico_existente = Pico.objects.filter(nome=pico_nome, cidade=cidade).order_by("id").first()
            if pico_existente is not None:
                continue

            pico_defaults = {}
            if "cidade" in pico_fields:
                pico_defaults["cidade"] = cidade
            if "latitude" in pico_fields:
                pico_defaults["latitude"] = lat
            if "longitude" in pico_fields:
                pico_defaults["longitude"] = lon
            if "orientacao_graus" in pico_fields:
                pico_defaults["orientacao_graus"] = orientacao
            if "slug" in pico_fields:
                pico_defaults["slug"] = _gerar_slug_unico(slugify(f"{pico_nome}-{cidade_nome}-{uf}"))
            if "ativo" in pico_fields:
                pico_defaults["ativo"] = True
            if "ambiente" in pico_fields and amb_choices:
                if "lagoa" in pico_nome.lower() and any(
                    "lagoa" in str(a).lower() for a in amb_choices
                ):
                    pico_defaults["ambiente"] = next(
                        a for a in amb_choices if "lagoa" in str(a).lower()
                    )
                else:
                    pico_defaults["ambiente"] = amb_choices[0]

            # Garante fallback seguro para qualquer outro campo obrigatório sem default
            for fname, field in pico_fields.items():
                if fname in ("id", "nome") or fname in pico_defaults:
                    continue
                if field.primary_key or field.auto_created:
                    continue
                if not field.null and not field.has_default():
                    val = _fallback_obrigatorio(field)
                    if val is not None:
                        pico_defaults[fname] = val

            Pico.objects.create(nome=pico_nome, **pico_defaults)
            criados += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Novos picos criados: {criados} | Total de picos na base: {Pico.objects.count()}"
            )
        )