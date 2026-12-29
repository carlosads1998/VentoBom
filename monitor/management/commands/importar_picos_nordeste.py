import json
import sys
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from monitor.models import Cidade, Estado, Pico

COORDENADAS_ESTADO_FALLBACK = {
    "MA": (Decimal("-2.5307"), Decimal("-44.3068"), 0),
    "PI": (Decimal("-2.9056"), Decimal("-41.7734"), 0),
    "CE": (Decimal("-3.7172"), Decimal("-38.5433"), 0),
    "RN": (Decimal("-5.7945"), Decimal("-35.2110"), 45),
    "PB": (Decimal("-7.1195"), Decimal("-34.8450"), 90),
    "PE": (Decimal("-8.0476"), Decimal("-34.8770"), 90),
    "AL": (Decimal("-9.6658"), Decimal("-35.7350"), 110),
    "SE": (Decimal("-10.9472"), Decimal("-37.0731"), 120),
    "BA": (Decimal("-12.9714"), Decimal("-38.5014"), 135),
}


class Command(BaseCommand):
    help = "Importa picos do picos_nordeste.json para Estado, Cidade e Pico sem duplicar."

    def add_arguments(self, parser):
        parser.add_argument(
            "--arquivo",
            default="picos_nordeste.json",
            help="Caminho para o JSON de picos",
        )
        parser.add_argument(
            "--atualizar-existentes",
            action="store_true",
            help="Atualiza nome, cidade e metadados de picos ja existentes pelo slug",
        )

    def handle(self, *args, **options):
        caminho = Path(options["arquivo"])
        if not caminho.exists():
            self.stderr.write(self.style.ERROR(f"Arquivo nao encontrado: {caminho}"))
            return

        with caminho.open("r", encoding="utf-8") as f:
            picos = json.load(f)

        total = len(picos)
        self.stdout.write(f"Importando {total} picos de {caminho}...")
        sys.stdout.flush()

        estados_cache = {e.sigla: e for e in Estado.objects.all()}
        cidades_cache = {(c.estado_id, c.nome): c for c in Cidade.objects.all()}
        picos_cache = {p.slug: p for p in Pico.objects.exclude(slug__isnull=True)}

        criados = 0
        atualizados = 0
        existentes = 0

        with transaction.atomic():
            for idx, item in enumerate(picos, start=1):
                uf = item["uf"].strip().upper()
                estado_nome = item["estado"].strip()
                cidade_nome = item["municipio"].strip()
                pico_nome = item["nome"].strip()[:120]
                slug = (item.get("slug") or slugify(f"{uf}-{cidade_nome}-{pico_nome}"))[:160]

                lat_fb, lon_fb, orient_fb = COORDENADAS_ESTADO_FALLBACK.get(
                    uf, (Decimal("-5.0000"), Decimal("-35.0000"), 90)
                )
                lat = Decimal(str(item["lat"])) if item.get("lat") is not None else lat_fb
                lon = Decimal(str(item["lon"])) if item.get("lon") is not None else lon_fb
                orient = (
                    int(item["orientacao_graus"])
                    if item.get("orientacao_graus") is not None
                    else orient_fb
                )
                ambiente = "LAGOA" if "lagoa" in pico_nome.lower() else "MAR"
                tipo_fundo = "LAMA" if ambiente == "LAGOA" else "AREIA"

                estado = estados_cache.get(uf)
                if estado is None:
                    estado, _ = Estado.objects.get_or_create(
                        sigla=uf,
                        defaults={"nome": estado_nome},
                    )
                    estados_cache[uf] = estado

                cidade_key = (estado.id, cidade_nome)
                cidade = cidades_cache.get(cidade_key)
                if cidade is None:
                    cidade, _ = Cidade.objects.get_or_create(
                        estado=estado,
                        nome=cidade_nome,
                    )
                    cidades_cache[cidade_key] = cidade

                pico_existente = picos_cache.get(slug)
                if pico_existente is None:
                    pico = Pico.objects.create(
                        slug=slug,
                        nome=pico_nome,
                        cidade=cidade,
                        ambiente=ambiente,
                        latitude=lat,
                        longitude=lon,
                        orientacao_graus=orient,
                        tipo_fundo=tipo_fundo,
                    )
                    picos_cache[slug] = pico
                    criados += 1
                elif options["atualizar_existentes"]:
                    pico_existente.nome = pico_nome
                    pico_existente.cidade = cidade
                    pico_existente.ambiente = ambiente
                    pico_existente.tipo_fundo = tipo_fundo
                    pico_existente.save(update_fields=["nome", "cidade", "ambiente", "tipo_fundo"])
                    atualizados += 1
                else:
                    existentes += 1

                if idx % 50 == 0 or idx == total:
                    self.stdout.write(
                        f"[{idx}/{total}] Criados: {criados} | Atualizados: {atualizados} | Existentes: {existentes}"
                    )
                    sys.stdout.flush()

        self.stdout.write(
            self.style.SUCCESS(
                f"Concluido! Criados: {criados} | Atualizados: {atualizados} "
                f"| Ja existiam: {existentes} | Total Pico: {Pico.objects.count()}"
            )
        )