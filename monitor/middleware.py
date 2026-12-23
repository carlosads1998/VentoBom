from django.shortcuts import redirect
from django.urls import reverse

from monitor.models import PerfilUsuario


class OnboardingPerfilMiddleware:
    PREFIXOS_LIBERADOS = (
        "/perfil/",
        "/sair/",
        "/accounts/",
        "/admin/",
        "/static/",
        "/media/",
        "/cron/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            path = request.path
            if not path.startswith(self.PREFIXOS_LIBERADOS):
                perfil, _ = PerfilUsuario.objects.get_or_create(usuario=request.user)
                if not perfil.perfil_completo:
                    return redirect(reverse("monitor:perfil"))

        return self.get_response(request)