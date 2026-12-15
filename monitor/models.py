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


class PerfilAtleta(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil_atleta")
    streak_atual = models.PositiveIntegerField(default=0)
    maior_streak = models.PositiveIntegerField(default=0)
    ultima_atividade_data = models.DateField(null=True, blank=True)
    meta_semanal_sessoes = models.PositiveIntegerField(default=4)
    bio = models.CharField(max_length=160, blank=True, default="")

    def __str__(self):
        return f"Perfil de {self.usuario.first_name or self.usuario.username}"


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
    titulo = models.CharField(max_length=90, blank=True, default="")
    texto = models.CharField(max_length=240)
    duracao_min = models.PositiveIntegerField(null=True, blank=True)
    distancia_km = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    conquista_destaque = models.CharField(max_length=80, blank=True, default="")
    streak_no_dia = models.PositiveIntegerField(default=1)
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
    REACAO_CHOICES = [
        ("shaka", "🤙 Shaka"),
        ("fogo", "🔥 Clássico"),
        ("forca", "👏 Força"),
    ]
    relato = models.ForeignKey(RelatoAoVivo, on_delete=models.CASCADE, related_name="curtidas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="curtidas_relatos")
    tipo = models.CharField(max_length=15, choices=REACAO_CHOICES, default="shaka")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("relato", "usuario")


class ComentarioRelato(models.Model):
    relato = models.ForeignKey(RelatoAoVivo, on_delete=models.CASCADE, related_name="comentarios")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comentarios_relatos")
    texto = models.CharField(max_length=220)
    is_incentivo = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em"]


class Desafio(models.Model):
    TIPO_CHOICES = [
        ("individual", "Individual"),
        ("coletivo", "Coletivo"),
    ]
    PERIODO_CHOICES = [
        ("semanal", "Semanal"),
        ("mensal", "Mensal"),
    ]
    METRICA_CHOICES = [
        ("km", "Quilômetros (km)"),
        ("sessoes", "Sessões na água"),
        ("minutos", "Minutos ativos"), ("picos", "Picos diferentes"),
    ]
    titulo = models.CharField(max_length=100)
    descricao = models.CharField(max_length=200, blank=True, default="")
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default="coletivo")
    periodo = models.CharField(max_length=20, choices=PERIODO_CHOICES, default="semanal")
    metrica = models.CharField(max_length=20, choices=METRICA_CHOICES, default="sessoes")
    meta_valor = models.DecimalField(max_digits=7, decimal_places=2, default=4)
    esporte = models.CharField(max_length=20, blank=True, default="")
    data_inicio = models.DateField()
    data_fim = models.DateField()
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["data_fim", "id"]

    def __str__(self):
        return self.titulo


class ParticipacaoDesafio(models.Model):
    desafio = models.ForeignKey(Desafio, on_delete=models.CASCADE, related_name="participantes")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="desafios_participando")
    progresso_atual = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    concluido = models.BooleanField(default=False)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("desafio", "usuario")


class GrupoComunidade(models.Model):
    nome = models.CharField(max_length=90)
    descricao = models.CharField(max_length=200, blank=True, default="")
    esporte = models.CharField(max_length=20, blank=True, default="")
    estado_sigla = models.CharField(max_length=2, default="CE")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class MembroGrupo(models.Model):
    grupo = models.ForeignKey(GrupoComunidade, on_delete=models.CASCADE, related_name="membros")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="grupos_comunidade")
    entrou_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("grupo", "usuario")


class ConviteTreino(models.Model):
    organizador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="convites_criados")
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="convites_treino")
    esporte = models.CharField(max_length=20, default="kite")
    titulo = models.CharField(max_length=100)
    data_hora_encontro = models.DateTimeField()
    observacao = models.CharField(max_length=180, blank=True, default="")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["data_hora_encontro"]


class PresencaTreino(models.Model):
    convite = models.ForeignKey(ConviteTreino, on_delete=models.CASCADE, related_name="presencas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="presencas_treino")
    confirmado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("convite", "usuario")


class MensagemGrupo(models.Model):
    grupo = models.ForeignKey(GrupoComunidade, on_delete=models.CASCADE, related_name="mensagens")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mensagens_grupo")
    texto = models.CharField(max_length=400)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em"]

    def __str__(self):
        return f"{self.grupo.nome} - {self.usuario}: {self.texto[:30]}"
