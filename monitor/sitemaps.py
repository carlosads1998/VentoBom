from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .models import Pico


class StaticViewSitemap(Sitemap):
    priority = 0.8
    changefreq = "daily"

    def items(self):
        return ["monitor:previsao", "monitor:rankings", "monitor:mural", "monitor:feed"]

    def location(self, item):
        return reverse(item)


class PicoSitemap(Sitemap):
    priority = 0.9
    changefreq = "hourly"

    def items(self):
        return Pico.objects.all().order_by("id")

    def location(self, obj):
        return f"{reverse('monitor:previsao')}?pico={obj.id}"