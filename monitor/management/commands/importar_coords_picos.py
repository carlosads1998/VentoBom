import csv
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand

from monitor.models import Pico


def _norm(texto):
    if not texto:
        return ""
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(s.lower().strip().split())


def _parse_decimal(valor):
    if valor is None:
        return None
    s = str(valor).strip().replace(",", ".")
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


class Command(BaseCommand):
    help = "Atualiza latitude/longitude dos picos a partir de coordenadas-picos.csv com filtro de confiança."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=str, help="Caminho para coordenadas-picos.csv")
        parser.add_argument("--dry-run", action="store_true", help="Apenas simula sem gravar no banco")
        parser.add_argument(
            "--incluir-baixa-confianca",
            action="store_true",
            help="Também aplica registros marcados com baixa confiança",
        )
        parser.add_argument(
            "--exportar-pendentes",
            type=str,
            default="pendentes-revisao.csv",
            help="Arquivo CSV para salvar registros não aplicados / revisão manual",
        )

    def handle(self, *args, **options):
        csv_path = Path(options["csv_path"])
        dry_run = options["dry_run"]
        incluir_baixa = options["incluir_baixa_confianca"]
        pendentes_path = Path(options["exportar_pendentes"])

        if not csv_path.exists():
            self.stderr.write(self.style.ERROR(f"Arquivo não encontrado: {csv_path}"))
            return

        picos = list(Pico.objects.select_related("cidade", "cidade__estado").all())
        por_slug = {p.slug.strip().lower(): p for p in picos if p.slug}
        por_nome_cidade_uf = {}
        por_nome = {}

        for p in picos:
            nome_n = _norm(p.nome)
            por_nome.setdefault(nome_n, []).append(p)
            cid_n = _norm(p.cidade.nome) if p.cidade else ""
            uf_n = _norm(p.cidade.estado.sigla) if (p.cidade and p.cidade.estado) else ""
            por_nome_cidade_uf.setdefault((nome_n, cid_n, uf_n), []).append(p)

        atualizados = 0
        sem_match = 0
        pendentes = []

        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            delim = ";" if sample.count(";") > sample.count(",") else ","
            reader = csv.DictReader(f, delimiter=delim)

            for row in reader:
                slug = (row.get("slug") or "").strip().lower()
                nome = (row.get("nome") or "").strip()
                cidade = (row.get("cidade") or "").strip()
                uf = (row.get("uf") or "").strip()

                lat = _parse_decimal(row.get("lat_exibicao"))
                lon = _parse_decimal(row.get("lng_exibicao"))

                confianca = (row.get("confianca") or "").strip().lower()
                obs = (row.get("observacao") or "").strip()
                baixa_confianca = confianca in ("baixa", "low", "revisar") or ("revisar" in obs.lower())

                pico = por_slug.get(slug) if slug else None
                if not pico:
                    chave = (_norm(nome), _norm(cidade), _norm(uf))
                    matches = por_nome_cidade_uf.get(chave, [])
                    if len(matches) == 1:
                        pico = matches[0]
                if not pico:
                    matches = por_nome.get(_norm(nome), [])
                    if len(matches) == 1:
                        pico = matches[0]

                if not pico or lat is None or lon is None:
                    sem_match += 1
                    pendentes.append({**row, "motivo": "sem_match_ou_coord_invalida"})
                    continue

                if baixa_confianca and not incluir_baixa:
                    pendentes.append({**row, "motivo": "baixa_confianca"})
                    continue

                if not dry_run:
                    pico.latitude = lat
                    pico.longitude = lon
                    pico.save(update_fields=["latitude", "longitude"])
                atualizados += 1

        if pendentes:
            fieldnames = list(pendentes[0].keys())
            with pendentes_path.open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(pendentes)

        modo = "DRY-RUN" if dry_run else "APLICADO"
        self.stdout.write(
            self.style.SUCCESS(
                f"[{modo}] Atualizados: {atualizados} | Sem match: {sem_match} | Pendentes exportados: {len(pendentes)} ({pendentes_path})"
            )
        )