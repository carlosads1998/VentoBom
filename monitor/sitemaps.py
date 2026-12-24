from django.contrib.sitemaps import Sitemap
from django.db.models import Max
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
        return (
            Pico.objects.exclude(slug__isnull=True)
            .exclude(slug="")
            .annotate(ultima_previsao=Max("previsoes__data_hora"))
            .order_by("id")
        )

    def location(self, obj):
        return obj.get_absolute_url()

    def lastmod(self, obj):
        return obj.ultima_previsao