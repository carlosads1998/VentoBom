import csv
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from monitor.models import Cidade, Estado, Pico, PortoReferencia

UF_NOMES = {
    "ES": "Espírito Santo",
    "RJ": "Rio de Janeiro",
    "SP": "São Paulo",
    "MG": "Minas Gerais",
    "SC": "Santa Catarina",
}


class Command(BaseCommand):
    help = "Importa ou atualiza picos a partir de um CSV (ex.: picos-sudeste.csv)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=str)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--apenas-sudeste", action="store_true")
        parser.add_argument("--ignorar-baixa-confianca", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        caminho = Path(options["csv_path"])
        if not caminho.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")

        ufs_sudeste = {"ES", "RJ", "SP", "MG"}
        criados = atualizados = ignorados = 0
        pico_fields = {f.name for f in Pico._meta.get_fields()}
        portos_existentes = set(PortoReferencia.objects.values_list("id", flat=True))

        with caminho.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                uf = (row.get("uf") or "").strip().upper()
                confianca = (row.get("confianca") or "").strip().lower()
                slug = (row.get("slug") or "").strip()
                nome = (row.get("nome") or "").strip()
                cidade_nome = (row.get("cidade") or "").strip()
                ambiente = (row.get("ambiente") or "MAR").strip().upper()

                if options["apenas_sudeste"] and uf not in ufs_sudeste:
                    ignorados += 1
                    continue
                if options["ignorar_baixa_confianca"] and confianca == "baixa":
                    ignorados += 1
                    continue

                estado, _ = Estado.objects.get_or_create(
                    sigla=uf,
                    defaults={"nome": UF_NOMES.get(uf, uf)},
                )
                cidade, _ = Cidade.objects.get_or_create(nome=cidade_nome, estado=estado)

                defaults = {
                    "nome": nome,
                    "cidade": cidade,
                    "ambiente": ambiente,
                    "tipo_fundo": "AREIA",
                    "defasagem_minutos": 0,
                    "amplitude_media_fallback": 2.0,
                }

                if "orientacao_graus" in pico_fields:
                    defaults["orientacao_graus"] = 180

                lat_ex = row.get("lat_exibicao")
                lng_ex = row.get("lng_exibicao")
                if lat_ex and "latitude" in pico_fields:
                    defaults["latitude"] = float(lat_ex)
                if lng_ex and "longitude" in pico_fields:
                    defaults["longitude"] = float(lng_ex)

                mapa_opcionais = {
                    "lat_coleta_onda": "lat_coleta_onda",
                    "lng_coleta_onda": "lng_coleta_onda",
                    "lat_coleta_vento": "lat_coleta_vento",
                    "lng_coleta_vento": "lng_coleta_vento",
                    "fonte": "fonte",
                    "observacao": "observacao",
                    "confianca": "confianca",
                }
                for col_csv, campo_model in mapa_opcionais.items():
                    if campo_model in pico_fields and row.get(col_csv) not in (None, ""):
                        defaults[campo_model] = (
                            float(row[col_csv])
                            if campo_model.startswith(("lat_", "lng_"))
                            else row[col_csv].strip()
                        )

                porto_raw = (row.get("porto_id") or "").strip()
                if porto_raw.isdigit():
                    pid = int(porto_raw)
                    if "porto_referencia" in pico_fields and pid in portos_existentes:
                        defaults["porto_referencia_id"] = pid
                    elif "porto_id" in pico_fields:
                        defaults["porto_id"] = pid

                _, created = Pico.objects.update_or_create(slug=slug, defaults=defaults)
                if created:
                    criados += 1
                else:
                    atualizados += 1

        if options["dry_run"]:
            transaction.set_rollback(True)
            self.stdout.write(
                self.style.WARNING(
                    f"[DRY-RUN] criados={criados}, atualizados={atualizados}, ignorados={ignorados}"
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Importação concluída: criados={criados}, atualizados={atualizados}, ignorados={ignorados}"
                )
            )
