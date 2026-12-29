import re

from django.core.management.base import BaseCommand
from django.utils.text import slugify
from monitor.models import Cidade, Estado, Pico


LAGOAS = [
    ("Ilha do Guajiru", "Itarema", [], "CE", -3.226, -39.268),
    ("Lagoa da Tabuba/Icaraí", "Caucaia", [], "CE", -3.658, -38.685),
    ("Lagoa dos Patos", "Itarema", [], "CE", -3.245, -39.310),
    ("Lagoa Grande", "Camocim", [], "CE", -2.938, -40.858),
    ("Lagoa Azul", "Cruz", [], "CE", -2.845, -40.375),
    ("Lagoa da Cobra", "Moitas", ["Amontada"], "CE", -3.175, -39.555),
    ("Lagoa do Parajuru", "Beberibe", [], "CE", -4.165, -38.120),
    ("Lagoa do Pontal de Maceió", "Fortim", [], "CE", -4.442, -37.775),
    ("Lagoa da Sabiaguaba", "Fortaleza", [], "CE", -3.782, -38.448),
    ("Lagoa do Rio Pacoti", "Aquiraz", [], "CE", -3.825, -38.435),
    ("Lagoa de Gostoso", "São Miguel do Gostoso", [], "RN", -5.135, -35.635),
    ("Lagoa de Cacimbinha", "Tibau do Sul", [], "RN", -6.225, -35.085),
    ("Lagoa do Portinho", "Barra Grande", ["Luís Correia"], "PI", -2.925, -41.735),
    ("Lagoa de Barra Grande/Macapá", "Cajueiro da Praia", [], "PI", -2.905, -41.415),
    ("Lagoas de Atins/Lençóis", "Barreirinhas", [], "MA", -2.565, -42.745),
    ("Lagoa do Mato", "Delta do Parnaíba", ["Parnaíba"], "PI", -2.765, -41.825),
]


def montar_slug(uf: str, cidade_nome: str, nome: str) -> str:
    texto = f"{uf.lower()}-{cidade_nome}-{nome}".replace("/", "-").replace("&", "-")
    return re.sub(r"-{2,}", "-", slugify(texto)).strip("-")


def resolver_cidade(cidade_nome: str, fallbacks: list[str], uf: str, criar: bool, dry_run: bool):
    candidatos = [cidade_nome, *fallbacks]
    for nome_cand in candidatos:
        cidade = Cidade.objects.filter(
            nome__iexact=nome_cand,
            estado__sigla__iexact=uf,
        ).first()
        if cidade:
            return cidade, nome_cand != cidade_nome

    if not criar:
        return None, False

    estado = Estado.objects.filter(sigla__iexact=uf).first()
    if not estado:
        return None, False

    if dry_run:
        return Cidade(nome=cidade_nome, estado=estado), False

    cidade, _ = Cidade.objects.get_or_create(estado=estado, nome=cidade_nome)
    return cidade, False


class Command(BaseCommand):
    help = "Adiciona as lagoas de kite em falta de forma idempotente"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simula a criação sem gravar na base de dados",
        )
        parser.add_argument(
            "--criar-cidades",
            action="store_true",
            help="Cria cidades ausentes na UF informada em vez de pular",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        criar_cidades = options["criar_cidades"]
        criadas = 0
        existentes = 0
        sem_cidade = 0

        for nome, cidade_nome, fallbacks, uf, lat, lon in LAGOAS:
            cidade, usou_fallback = resolver_cidade(
                cidade_nome, fallbacks, uf, criar_cidades, dry_run
            )
            if not cidade:
                sem_cidade += 1
                self.stdout.write(
                    self.style.WARNING(f"[SEM CIDADE] {uf} | {cidade_nome} -> {nome}")
                )
                continue

            slug = montar_slug(uf, cidade.nome, nome)
            if Pico.objects.filter(slug=slug).exists():
                existentes += 1
                self.stdout.write(f"[EXISTE] {slug}")
                continue

            if not dry_run:
                Pico.objects.create(
                    nome=nome,
                    slug=slug,
                    cidade=cidade,
                    ambiente="LAGOA",
                    tipo_fundo="LAMA",
                    latitude=lat,
                    longitude=lon,
                    orientacao_graus=0,
                )

            criadas += 1
            extra = f" (fallback: {cidade.nome})" if usou_fallback else ""
            prefixo = "[DRY-RUN]" if dry_run else "[CRIADA]"
            self.stdout.write(self.style.SUCCESS(f"{prefixo} {slug}{extra}"))

        self.stdout.write("-" * 60)
        self.stdout.write(
            f"Resumo: {criadas} criadas | {existentes} existentes | {sem_cidade} sem cidade"
        )