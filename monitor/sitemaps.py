from django.contrib.sitemaps import Sitemap
from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from .models import Cidade, Estado, Pico


class StaticViewSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8
    protocol = "https"

    def items(self):
        return [
            "monitor:previsao",
            "monitor:rankings",
            "monitor:mural",
            "monitor:feed",
        ]

    def location(self, item):
        return reverse(item)


class EstadoSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.7
    protocol = "https"

    def items(self):
        return list(Estado.objects.order_by("sigla"))

    def location(self, obj):
        return reverse("monitor:estado_detalhe", kwargs={"sigla": obj.sigla.lower()})


class CidadeSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.75
    protocol = "https"

    def items(self):
        return list(
            Cidade.objects.select_related("estado")
            .annotate(qtd=Count("picos"))
            .filter(qtd__gt=0)
            .order_by("estado__sigla", "nome")
        )

    def location(self, obj):
        return reverse(
            "monitor:cidade_detalhe",
            kwargs={"sigla": obj.estado.sigla.lower(), "cidade_slug": slugify(obj.nome)},
        )


class PicoSitemap(Sitemap):
    changefreq = "hourly"
    priority = 0.9
    protocol = "https"

    def items(self):
        agora = timezone.now()
        return (
            Pico.objects.exclude(slug__isnull=True)
            .exclude(slug="")
            .annotate(
                ultima_previsao=Max(
                    "previsoes__data_hora",
                    filter=Q(previsoes__data_hora__lte=agora),
                )
            )
            .order_by("id")
        )

    def location(self, obj):
        return obj.get_absolute_url()

    def lastmod(self, obj):
        return obj.ultima_previsao