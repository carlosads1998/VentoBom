from django.conf import settings
from django.db import models


class Estado(models.Model):
    sigla = models.CharField(max_length=2, unique=True)
    nome = models.CharField(max_length=50)

    class Meta:
        ordering = ["sigla"]

    def __str__(self):
        return f"{self.nome} ({self.sigla})"


class Cidade(models.Model):
    estado = models.ForeignKey(Estado, on_delete=models.CASCADE, related_name="cidades")
    nome = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)

    class Meta:
        unique_together = ("estado", "slug")
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} - {self.estado.sigla}"


class Pico(models.Model):
    cidade = models.ForeignKey(Cidade, on_delete=models.CASCADE, related_name="picos")
    nome = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    angulo_costa = models.IntegerField(help_text="Azimute 0-360° para onde a praia olha")
    tipo_fundo = models.CharField(max_length=30, default="areia")
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nome} ({self.cidade.nome})"


class PrevisaoHoraria(models.Model):
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="previsoes")
    data_hora = models.DateTimeField()
    onda_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    onda_periodo_s = models.IntegerField(null=True)
    onda_direcao_graus = models.IntegerField(null=True)
    vento_velocidade_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True)
    vento_rajada_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True)
    vento_direcao_graus = models.IntegerField(null=True)
    mare_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True)

    class Meta:
        unique_together = ("pico", "data_hora")
        ordering = ["data_hora"]


class RelatoAoVivo(models.Model):
    STATUS_CHOICES = [
        ("na_agua", "Na água"),
        ("na_areia", "Na areia"),
        ("chegando", "Chegando agora"),
    ]
    ESPORTE_CHOICES = [
        ("kite", "Kite"),
        ("surf", "Surf"),
        ("sup", "SUP"),
        ("natacao", "Natação"),
    ]
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="relatos")
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="relatos")
    esporte = models.CharField(max_length=20, choices=ESPORTE_CHOICES, default="kite")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="na_agua")
    texto = models.CharField(max_length=240)
    foto_url = models.URLField(blank=True, null=True)
    pontos = models.PositiveIntegerField(default=10)
    is_primeiro_da_agua = models.BooleanField(default=False)
    bonus_streak = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em"]

    def __str__(self):
        return f"{self.usuario.first_name or self.usuario.username} @ {self.pico.nome}"


class CurtidaRelato(models.Model):
    relato = models.ForeignKey(RelatoAoVivo, on_delete=models.CASCADE, related_name="curtidas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="curtidas_relatos")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("relato", "usuario")