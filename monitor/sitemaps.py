from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .models import Pico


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


class PicoSitemap(Sitemap):
    changefreq = "hourly"
    priority = 0.9
    protocol = "https"

    def items(self):
        return Pico.objects.exclude(slug__isnull=True).exclude(slug="").order_by("id")

    def location(self, obj):
        return obj.get_absolute_url()

    def lastmod(self, obj):
        for campo in ("atualizado_em", "ultima_atualizacao", "modificado_em"):
            valor = getattr(obj, campo, None)
            if valor:
                return valor
        return None