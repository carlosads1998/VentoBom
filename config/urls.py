from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path

# vamos criar este arquivo no passo 2
from monitor.sitemaps import StaticViewSitemap, PicoSitemap

sitemaps = {
    "static": StaticViewSitemap,
    "picos": PicoSitemap,
}


def google_verification(request):
    return HttpResponse(
        "google-site-verification: google890b79a9a4512aa3.html",
        content_type="text/html",
    )


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        f"Sitemap: {request.scheme}://{request.get_host()}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("google890b79a9a4512aa3.html", google_verification),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("", include(("monitor.urls", "monitor"), namespace="monitor")),
    path("accounts/", include("allauth.urls")),
]