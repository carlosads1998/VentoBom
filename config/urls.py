from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path

from monitor.sitemaps import CidadeSitemap, EstadoSitemap, PicoSitemap, StaticViewSitemap

sitemaps = {
    "static": StaticViewSitemap,
    "estados": EstadoSitemap,
    "cidades": CidadeSitemap,
    "picos": PicoSitemap,
}


def google_verification(request):
    return HttpResponse(
        "google-site-verification: google188dbed567f59a3a.html",
        content_type="text/html",
    )


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Sitemap: https://swellnow.com.br/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("google188dbed567f59a3a.html", google_verification),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("", include(("monitor.urls", "monitor"), namespace="monitor")),
    path("accounts/", include("allauth.urls")),
]