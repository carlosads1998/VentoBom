from django.core.management.base import BaseCommand
from django.db import transaction

from monitor.models import Cidade, Estado, Pico


PICOS_CE_RN = [
    # --- PRIORIDADE 1: CEARÁ (CE) ---
    {"nome": "Prainha", "ambiente": "MAR", "cidade": "Aquiraz", "uf": "CE", "lat": -3.8615, "lng": -38.3965, "orientacao": 45},
    {"nome": "Iguape", "ambiente": "MAR", "cidade": "Aquiraz", "uf": "CE", "lat": -3.8962, "lng": -38.3621, "orientacao": 55},
    {"nome": "Caponga", "ambiente": "MAR", "cidade": "Cascavel", "uf": "CE", "lat": -4.0342, "lng": -38.1984, "orientacao": 60},
    {"nome": "Pontal do Maceió", "ambiente": "MAR", "cidade": "Fortim", "uf": "CE", "lat": -4.4425, "lng": -37.7752, "orientacao": 50},
    {"nome": "Lagoinha", "ambiente": "MAR", "cidade": "Paraipaba", "uf": "CE", "lat": -3.5245, "lng": -39.1248, "orientacao": 15},
    {"nome": "Mundaú", "ambiente": "MAR", "cidade": "Trairi", "uf": "CE", "lat": -3.4572, "lng": -39.3541, "orientacao": 10},
    {"nome": "Praia do Pacheco", "ambiente": "MAR", "cidade": "Caucaia", "uf": "CE", "lat": -3.7024, "lng": -38.6182, "orientacao": 20},
    {"nome": "Acaraú", "ambiente": "MAR", "cidade": "Acaraú", "uf": "CE", "lat": -2.8856, "lng": -40.1164, "orientacao": 5},
    {"nome": "Camocim", "ambiente": "MAR", "cidade": "Camocim", "uf": "CE", "lat": -2.9018, "lng": -40.8425, "orientacao": 355},
    {"nome": "Bitupitá", "ambiente": "MAR", "cidade": "Barroquinha", "uf": "CE", "lat": -2.9521, "lng": -41.2468, "orientacao": 350},
    {"nome": "Lagoa de Jijoca", "ambiente": "LAGOA", "cidade": "Jijoca de Jericoacoara", "uf": "CE", "lat": -2.8894, "lng": -40.4832, "orientacao": 90},
    {"nome": "Lagoa do Tapará", "ambiente": "LAGOA", "cidade": "Camocim", "uf": "CE", "lat": -2.9312, "lng": -40.8290, "orientacao": 90},
    {"nome": "Lagoa da Encantada", "ambiente": "LAGOA", "cidade": "Aquiraz", "uf": "CE", "lat": -3.9640, "lng": -38.3480, "orientacao": 90},

    # --- PRIORIDADE 2: RIO GRANDE DO NORTE (RN) ---
    {"nome": "Ponta Negra", "ambiente": "MAR", "cidade": "Natal", "uf": "RN", "lat": -5.8794, "lng": -35.1686, "orientacao": 95},
    {"nome": "Praia do Meio", "ambiente": "MAR", "cidade": "Natal", "uf": "RN", "lat": -5.7812, "lng": -35.1954, "orientacao": 75},
    {"nome": "Redinha", "ambiente": "MAR", "cidade": "Natal", "uf": "RN", "lat": -5.7478, "lng": -35.2032, "orientacao": 45},
    {"nome": "Genipabu", "ambiente": "MAR", "cidade": "Extremoz", "uf": "RN", "lat": -5.6852, "lng": -35.2064, "orientacao": 55},
    {"nome": "Pitangui", "ambiente": "MAR", "cidade": "Ceará-Mirim", "uf": "RN", "lat": -5.6054, "lng": -35.2289, "orientacao": 60},
    {"nome": "Maracajaú", "ambiente": "MAR", "cidade": "Maxaranguape", "uf": "RN", "lat": -5.4375, "lng": -35.2618, "orientacao": 70},
    {"nome": "Touros", "ambiente": "MAR", "cidade": "Touros", "uf": "RN", "lat": -5.1964, "lng": -35.4621, "orientacao": 65},
    {"nome": "Perobas", "ambiente": "MAR", "cidade": "Touros", "uf": "RN", "lat": -5.1186, "lng": -35.5124, "orientacao": 50},
    {"nome": "Caiçara do Norte", "ambiente": "MAR", "cidade": "Caiçara do Norte", "uf": "RN", "lat": -5.0632, "lng": -36.0468, "orientacao": 15},
    {"nome": "Macau", "ambiente": "MAR", "cidade": "Macau", "uf": "RN", "lat": -5.1145, "lng": -36.6341, "orientacao": 5},
    {"nome": "Tibau", "ambiente": "MAR", "cidade": "Tibau", "uf": "RN", "lat": -4.8412, "lng": -37.2519, "orientacao": 10},
    {"nome": "Baía Formosa", "ambiente": "MAR", "cidade": "Baía Formosa", "uf": "RN", "lat": -6.3698, "lng": -35.0024, "orientacao": 105},
    {"nome": "Sagi", "ambiente": "MAR", "cidade": "Baía Formosa", "uf": "RN", "lat": -6.4531, "lng": -34.9782, "orientacao": 110},
    {"nome": "Lagoa de Extremoz", "ambiente": "LAGOA", "cidade": "Extremoz", "uf": "RN", "lat": -5.7021, "lng": -35.2745, "orientacao": 90},
    {"nome": "Lagoa de Pitangui", "ambiente": "LAGOA", "cidade": "Ceará-Mirim", "uf": "RN", "lat": -5.6098, "lng": -35.2412, "orientacao": 90},
]


class Command(BaseCommand):
    help = "Cadastra picos de Mar e Lagoa prioritários do Ceará (CE) e Rio Grande do Norte (RN)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Apenas mostra o que seria criado sem gravar no banco.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        criados = 0
        ignorados = 0

        for item in PICOS_CE_RN:
            estado, _ = Estado.objects.get_or_create(
                sigla=item["uf"],
                defaults={"nome": "Ceará" if item["uf"] == "CE" else "Rio Grande do Norte"},
            )
            cidade, _ = Cidade.objects.get_or_create(
                nome=item["cidade"],
                estado=estado,
            )

            existe = Pico.objects.filter(
                nome__iexact=item["nome"],
                ambiente=item["ambiente"],
                cidade=cidade,
            ).exists()

            if existe:
                ignorados += 1
                continue

            if not dry_run:
                Pico.objects.create(
                    nome=item["nome"],
                    ambiente=item["ambiente"],
                    cidade=cidade,
                    latitude=item["lat"],
                    longitude=item["lng"],
                    orientacao_graus=item["orientacao"],
                )
            criados += 1
            self.stdout.write(f"[{'DRY' if dry_run else 'OK'}] {item['uf']} | {item['ambiente']} | {item['nome']} ({item['cidade']})")

        self.stdout.write(self.style.SUCCESS(f"Concluído: {criados} criados, {ignorados} já existentes."))