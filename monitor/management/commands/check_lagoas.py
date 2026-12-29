from django.core.management.base import BaseCommand
from django.utils import timezone
from monitor.models import Pico


class Command(BaseCommand):
    help = "Audita todas as lagoas cadastradas no SwellNow"

    def add_arguments(self, parser):
        parser.add_argument(
            "--max-horas-previsao",
            type=int,
            default=12,
            help="Alerta se a previsão futura mais recente não cobrir as próximas N horas",
        )

    def handle(self, *args, **options):
        limite_horas = options["max_horas_previsao"]
        agora = timezone.now()

        lagoas = (
            Pico.objects.select_related("cidade__estado")
            .filter(ambiente__iexact="LAGOA")
            .order_by("cidade__nome", "nome")
        )
        total = lagoas.count()

        self.stdout.write(self.style.MIGRATE_HEADING(f"Total de lagoas: {total}"))
        if total == 0:
            self.stdout.write(self.style.WARNING("Nenhuma lagoa encontrada."))
            return

        slugs_vistos = set()
        problemas = 0

        for pico in lagoas:
            falhas = []
            cidade = pico.cidade
            estado = (
                cidade.estado.sigla
                if cidade and getattr(cidade, "estado", None)
                else "??"
            )

            if not pico.slug:
                falhas.append("sem slug")
            elif pico.slug in slugs_vistos:
                falhas.append(f"slug duplicado ({pico.slug})")
            slugs_vistos.add(pico.slug)

            if not cidade:
                falhas.append("sem cidade")

            if pico.latitude is None or pico.longitude is None:
                falhas.append("sem coordenadas")

            ultima_prev = pico.previsoes.order_by("-data_hora").first()
            if not ultima_prev:
                falhas.append("sem previsão")
            else:
                if ultima_prev.data_hora <= agora:
                    falhas.append("sem previsão futura")
                elif (ultima_prev.data_hora - agora).total_seconds() / 3600 < limite_horas:
                    horas_restantes = (ultima_prev.data_hora - agora).total_seconds() / 3600
                    falhas.append(f"pouca previsão futura ({horas_restantes:.1f}h)")

                vento = getattr(ultima_prev, "vento_velocidade_knots", None)
                if vento is None:
                    falhas.append("sem vento")

            if falhas:
                problemas += 1
                self.stdout.write(
                    self.style.ERROR(
                        f"[FALHA] {estado} | {pico.nome} ({pico.slug}) -> {', '.join(falhas)}"
                    )
                )
            else:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"[OK]    {estado} | {pico.nome} ({pico.slug})"
                    )
                )

        # Alerta extra: nomes com "lagoa" que não estão marcados como ambiente="LAGOA"
        suspeitos = (
            Pico.objects.select_related("cidade__estado")
            .filter(nome__icontains="lagoa")
            .exclude(ambiente__iexact="LAGOA")
            .order_by("cidade__estado__sigla", "nome")
        )
        if suspeitos.exists():
            self.stdout.write(
                self.style.WARNING("\nPossíveis lagoas com ambiente diferente de 'LAGOA':")
            )
            for p in suspeitos:
                uf = (
                    p.cidade.estado.sigla
                    if p.cidade and getattr(p.cidade, "estado", None)
                    else "??"
                )
                self.stdout.write(
                    self.style.WARNING(
                        f"  - {uf} | {p.nome} ({p.slug}) -> ambiente={p.ambiente!r}"
                    )
                )

        self.stdout.write("-" * 60)
        self.stdout.write(f"Resumo: {total - problemas} OK | {problemas} com problemas")