import io
import re

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .models import AnuncioTrip, PerfilUsuario


class AnuncioTripForm(forms.ModelForm):
    class Meta:
        model = AnuncioTrip
        fields = [
            "categoria",
            "titulo",
            "cidade_origem",
            "picos_rota",
            "data_partida",
            "duracao_dias",
            "vagas_disponiveis",
            "preco_estimado",
            "estadia_inclusa",
            "alimentacao_inclusa",
            "transfer_incluso",
            "estadia_resumo",
            "contato_link",
        ]
        widgets = {
            "data_partida": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "picos_rota": forms.SelectMultiple(attrs={"class": "form-select", "size": 5}),
            "estadia_resumo": forms.TextInput(
                attrs={"placeholder": "Ex.: Pousada pé na areia com café da manhã"}
            ),
            "contato_link": forms.TextInput(
                attrs={"placeholder": "https://wa.me/5585..., @perfil ou instagram.com/perfil"}
            ),
        }

    def clean_contato_link(self):
        valor = (self.cleaned_data.get("contato_link") or "").strip()
        if not valor:
            return ""

        # Já é URL completa
        if valor.startswith(("https://", "http://")):
            return valor

        # instagram.com/perfil sem esquema
        if valor.lower().startswith(("instagram.com/", "www.instagram.com/")):
            return f"https://{valor}"

        # @perfil do Instagram
        if valor.startswith("@"):
            usuario = re.sub(r"[^A-Za-z0-9._]", "", valor[1:])
            if not usuario:
                raise forms.ValidationError("Informe um @perfil válido do Instagram.")
            return f"https://instagram.com/{usuario}"

        # Número de WhatsApp (só dígitos / espaços / + / -)
        digitos = re.sub(r"\D", "", valor)
        if len(digitos) >= 10:
            if not digitos.startswith("55") and len(digitos) in (10, 11):
                digitos = f"55{digitos}"
            return f"https://wa.me/{digitos}"

        # Fallback: trata como username do Instagram
        usuario = re.sub(r"[^A-Za-z0-9._]", "", valor)
        if usuario:
            return f"https://instagram.com/{usuario}"

        raise forms.ValidationError("Informe um link do WhatsApp, número ou @ do Instagram.")


class PerfilUsuarioForm(forms.ModelForm):
    MAX_BYTES = 3 * 1024 * 1024  # 3 MB

    class Meta:
        model = PerfilUsuario
        fields = [
            "apelido",
            "modalidade_principal",
            "cidade_base",
            "bio",
            "foto",
        ]
        widgets = {
            "apelido": forms.TextInput(attrs={"placeholder": "Como quer ser chamado"}),
            "bio": forms.Textarea(
                attrs={"rows": 2, "maxlength": 160, "placeholder": "Ex.: Surf e kite no CE"}
            ),
        }

    def clean_foto(self):
        foto = self.cleaned_data.get("foto")
        if not foto:
            return foto
        if foto.size > self.MAX_BYTES:
            raise ValidationError("A imagem deve ter no máximo 3 MB.")

        try:
            img = Image.open(foto)
            img.verify()
            foto.seek(0)
            img = Image.open(foto)
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((400, 400))
        except Exception:
            raise ValidationError("Envie um arquivo de imagem válido (JPG, PNG ou WebP).")

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85, optimize=True)
        return ContentFile(buf.getvalue(), name="avatar.jpg")