from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path
from django.views.decorators.cache import cache_control

from monitor.sitemaps import CidadeSitemap, EstadoSitemap, PicoSitemap, StaticViewSitemap

sitemaps = {
    "static": StaticViewSitemap,
    "estados": EstadoSitemap,
    "cidades": CidadeSitemap,
    "picos": PicoSitemap,
}

BOTS_BLOQUEADOS = (
    "tphotobot",
    "RiverBot",
    "SledBot",
)


def google_verification(request):
    return HttpResponse(
        "google-site-verification: google188dbed567f59a3a.html",
        content_type="text/html",
    )


@cache_control(public=True, max_age=3600)
def robots_txt(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /accounts/",
        "",
    ]
    for bot in BOTS_BLOQUEADOS:
        lines.extend(
            [
                f"User-agent: {bot}",
                "Disallow: /",
                "",
            ]
        )
    lines.append("Sitemap: https://swellnow.com.br/sitemap.xml")
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("google188dbed567f59a3a.html", google_verification),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("", include(("monitor.urls", "monitor"), namespace="monitor")),
    path("accounts/", include("allauth.urls")),
]