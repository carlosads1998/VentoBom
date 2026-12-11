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
