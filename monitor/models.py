import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


def _caminho_avatar_perfil(instance, filename: str) -> str:
    ext = ".jpg"
    if filename and "." in filename:
        ext_cand = "." + filename.rsplit(".", 1)[-1].lower()
        if ext_cand in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg" if ext_cand == ".jpeg" else ext_cand
    return f"perfis/{instance.usuario_id or 'anon'}/{uuid.uuid4().hex}{ext}"


class Estado(models.Model):
    nome = models.CharField(max_length=50)
    sigla = models.CharField(max_length=2, unique=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} ({self.sigla})"


class Cidade(models.Model):
    estado = models.ForeignKey(Estado, on_delete=models.CASCADE, related_name="cidades")
    nome = models.CharField(max_length=100)

    class Meta:
        ordering = ["nome"]
        unique_together = ("estado", "nome")

    def __str__(self):
        return f"{self.nome} - {self.estado.sigla}"


class PortoReferencia(models.Model):
    nome = models.CharField(max_length=100)
    codigo_chm = models.CharField(max_length=20, unique=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} ({self.codigo_chm})"


class ExtremoMare(models.Model):
    TIPO_CHOICES = (
        ("PREAMAR", "Preamar"),
        ("BAIXAMAR", "Baixa-mar"),
    )
    porto = models.ForeignKey(
        PortoReferencia, on_delete=models.CASCADE, related_name="extremos_mare"
    )
    data_hora = models.DateTimeField(db_index=True)
    altura_metros = models.DecimalField(max_digits=4, decimal_places=2)
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)

    class Meta:
        ordering = ["data_hora"]
        unique_together = ("porto", "data_hora")
        indexes = [
            models.Index(fields=["porto", "data_hora"]),
        ]

    def __str__(self):
        return f"{self.porto.nome} | {self.tipo}: {self.altura_metros}m ({self.data_hora})"


class Pico(models.Model):
    AMBIENTE_CHOICES = (
        ("MAR", "Mar"),
        ("LAGOA", "Lagoa"),
    )
    FUNDO_CHOICES = (
        ("AREIA", "Areia / Beach Break"),
        ("CORAL", "Recife / Coral"),
        ("PEDRA", "Pedra / Point Break"),
        ("LAMA", "Lama / Misto (Lagoa)"),
    )

    cidade = models.ForeignKey(Cidade, on_delete=models.CASCADE, related_name="picos")
    nome = models.CharField(max_length=120)
    slug = models.SlugField(max_length=160, unique=True, null=True, blank=True, db_index=True)
    ambiente = models.CharField(max_length=10, choices=AMBIENTE_CHOICES, default="MAR")
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    orientacao_graus = models.PositiveSmallIntegerField(validators=[MaxValueValidator(359)])
    tipo_fundo = models.CharField(max_length=10, choices=FUNDO_CHOICES, default="AREIA")

    porto_referencia = models.ForeignKey(
        PortoReferencia,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="picos",
    )
    defasagem_minutos = models.IntegerField(default=0)
    amplitude_media_fallback = models.DecimalField(
        max_digits=4, decimal_places=2, default=2.00
    )

    class Meta:
        ordering = ["nome"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.nome) or "pico"
            slug = base_slug
            contador = 2
            while Pico.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{contador}"
                contador += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("monitor:pico_detalhe", kwargs={"slug": self.slug})

    def resumo_avaliacao(self):
        agregado = self.checkins.aggregate(
            media=models.Avg("avaliacao_pico"),
            total=models.Count("id"),
        )
        return {
            "media": round(agregado["media"], 1) if agregado["media"] else 0.0,
            "total": agregado["total"] or 0,
        }

    def __str__(self):
        return f"{self.nome} ({self.get_ambiente_display()}) - {self.cidade.nome}"


class PrevisaoHoraria(models.Model):
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="previsoes")
    data_hora = models.DateTimeField(db_index=True)

    temperatura_ar = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    vento_velocidade_knots = models.DecimalField(max_digits=4, decimal_places=1)
    vento_rajada_knots = models.DecimalField(max_digits=4, decimal_places=1)
    vento_direcao_graus = models.PositiveSmallIntegerField()
    direcao_vento_relativa = models.CharField(max_length=20)
    precipitacao_mm = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    cobertura_nuvens_pct = models.PositiveSmallIntegerField(default=0)
    indice_uv = models.DecimalField(max_digits=4, decimal_places=1, default=0.0)

    swell_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    swell_periodo_s = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    swell_direcao_graus = models.PositiveSmallIntegerField(null=True, blank=True)
    onda_total_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    onda_total_periodo_s = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    temperatura_agua = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)

    mare_altura_m = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    mare_tendencia = models.CharField(
        max_length=15,
        null=True,
        blank=True,
        choices=(
            ("ENCHENDO", "Enchendo"),
            ("CHEIA", "Cheia"),
            ("VAZANDO", "Vazando"),
            ("SECA", "Seca"),
        ),
    )

    class Meta:
        ordering = ["data_hora"]
        unique_together = ("pico", "data_hora")
        indexes = [
            models.Index(fields=["pico", "data_hora"]),
        ]

    def __str__(self):
        return f"{self.pico.nome} @ {self.data_hora}"


class ScoreModalidadeHorario(models.Model):
    MODALIDADE_CHOICES = (
        ("surf", "Surf"),
        ("bodyboard", "Bodyboard"),
        ("kitesurf", "Kitesurf"),
        ("windsurf", "Windsurf"),
        ("natacao", "Natação"),
        ("sup", "SUP"),
    )
    CLASSIFICACAO_CHOICES = (
        ("RUIM", "Ruim"),
        ("REGULAR", "Regular"),
        ("BOM", "Bom"),
        ("EPICO", "Épico"),
    )

    previsao = models.ForeignKey(PrevisaoHoraria, on_delete=models.CASCADE, related_name="scores")
    modalidade = models.CharField(max_length=20, choices=MODALIDADE_CHOICES)
    score_numerico = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    classificacao = models.CharField(max_length=10, choices=CLASSIFICACAO_CHOICES)

    class Meta:
        unique_together = ("previsao", "modalidade")

    def __str__(self):
        return f"{self.previsao_id} | {self.modalidade}: {self.score_numerico} ({self.classificacao})"


class CheckIn(models.Model):
    MODALIDADE_CHOICES = ScoreModalidadeHorario.MODALIDADE_CHOICES

    usuario = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="checkins"
    )
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="checkins")
    modalidade = models.CharField(max_length=20, choices=MODALIDADE_CHOICES)
    data_hora_sessao = models.DateTimeField(default=timezone.now)

    avaliacao_pico = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(5)]
    )
    comentario = models.TextField(blank=True)
    foto = models.ImageField(upload_to="checkins/%Y/%m/", null=True, blank=True)
    bateu_com_previsao = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        if self.pico_id and self.pico.ambiente == "LAGOA" and self.modalidade in ["surf", "bodyboard"]:
            raise ValidationError(
                f"A modalidade {self.get_modalidade_display()} não é permitida em ambientes de Lagoa."
            )

    class Meta:
        ordering = ["-data_hora_sessao"]

    def __str__(self):
        return f"CheckIn #{self.pk} - {self.pico.nome} ({self.avaliacao_pico}/5)"


class ReacaoCheckIn(models.Model):
    EMOJI_CHOICES = (
        ("foguinho", "🔥"),
        ("onda", "🌊"),
        ("hangloose", "🤙"),
    )

    checkin = models.ForeignKey(CheckIn, on_delete=models.CASCADE, related_name="reacoes")
    emoji = models.CharField(max_length=16, choices=EMOJI_CHOICES, default="foguinho")
    autor_nome = models.CharField(max_length=80, default="Galera SwellON")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em"]


class Tarefa(models.Model):
    CATEGORIA_CHOICES = (
        ("FREQUENCIA", "Frequência de Sessões"),
        ("EXPLORACAO", "Exploração de Picos"),
        ("ENGAJAMENTO", "Engajamento Comunitário"),
    )

    titulo = models.CharField(max_length=150)
    descricao = models.TextField()
    pontos_recompensa = models.PositiveIntegerField(default=50)
    categoria = models.CharField(max_length=20, choices=CATEGORIA_CHOICES, default="FREQUENCIA")
    meta_requisito = models.PositiveIntegerField(default=1)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.titulo} (+{self.pontos_recompensa} pts)"


class ConclusaoTarefa(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tarefas_concluidas")
    tarefa = models.ForeignKey(Tarefa, on_delete=models.CASCADE, related_name="conclusoes")
    concluido_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("usuario", "tarefa")


class AvisoMural(models.Model):
    MODALIDADE_CHOICES = ScoreModalidadeHorario.MODALIDADE_CHOICES

    autor = models.ForeignKey(User, on_delete=models.CASCADE, related_name="avisos_mural")
    pico = models.ForeignKey(Pico, on_delete=models.CASCADE, related_name="avisos_mural")
    modalidade = models.CharField(max_length=20, choices=MODALIDADE_CHOICES)
    horario_inicio = models.DateTimeField()
    horario_fim = models.DateTimeField()
    recado = models.TextField(max_length=500)
    confirmados = models.ManyToManyField(User, related_name="presencas_confirmadas", blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-horario_inicio"]

    def __str__(self):
        return f"Bora? {self.pico.nome} | {self.get_modalidade_display()}"


class ComentarioAviso(models.Model):
    aviso = models.ForeignKey(AvisoMural, on_delete=models.CASCADE, related_name="comentarios")
    autor = models.ForeignKey(User, on_delete=models.CASCADE, related_name="comentarios_mural")
    texto = models.TextField(max_length=300)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em"]


class PontuacaoEvento(models.Model):
    TIPO_CHOICES = (
        ("CHECKIN", "Check-in Realizado"),
        ("FOTO", "Check-in com Foto"),
        ("VOU_JUNTO", "Confirmação em Bora?"),
        ("AVISO_MURAL", "Criação de Bora?"),
        ("TAREFA", "Conclusão de Tarefa"),
        ("REACAO", "Reação em Check-in"),
    )

    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="pontos_eventos")
    tipo_evento = models.CharField(max_length=20, choices=TIPO_CHOICES)
    pontos = models.IntegerField()
    modalidade = models.CharField(
        max_length=20,
        choices=ScoreModalidadeHorario.MODALIDADE_CHOICES,
        null=True,
        blank=True,
    )
    data_referencia = models.DateField(default=timezone.now, db_index=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["data_referencia", "modalidade"]),
            models.Index(fields=["usuario", "data_referencia"]),
        ]


class PostagemMural(models.Model):
    pico = models.ForeignKey(
        Pico,
        on_delete=models.CASCADE,
        related_name="postagens_mural",
    )
    modalidade = models.CharField(
        max_length=20,
        choices=ScoreModalidadeHorario.MODALIDADE_CHOICES,
        default="surf",
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="postagens_mural",
    )
    autor_nome = models.CharField(max_length=80)
    horario_alvo = models.DateTimeField()
    mensagem = models.CharField(max_length=280)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["horario_alvo", "-criado_em"]

    def __str__(self) -> str:
        return f"{self.pico.nome} ({self.get_modalidade_display()}) - {self.autor_nome}"


class PresencaMural(models.Model):
    postagem = models.ForeignKey(
        PostagemMural,
        on_delete=models.CASCADE,
        related_name="presencas",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="presencas_mural",
    )
    participante_nome = models.CharField(max_length=80)
    confirmado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["confirmado_em"]
        constraints = [
            models.UniqueConstraint(
                fields=["postagem", "participante_nome"],
                name="unique_presenca_por_nome_postagem",
            )
        ]

    def __str__(self) -> str:
        return f"{self.participante_nome} -> {self.postagem_id}"


class AnuncioTrip(models.Model):
    class Categoria(models.TextChoices):
        SURF_TRIP = "SURF_TRIP", "SurfTrip"
        KITE_TRIP = "KITE_TRIP", "Kite Trip"
        DOWNWIND = "DOWNWIND", "Downwind"

    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="anuncios_trip",
    )
    categoria = models.CharField(
        max_length=20,
        choices=Categoria.choices,
        default=Categoria.SURF_TRIP,
    )
    titulo = models.CharField(max_length=120)
    cidade_origem = models.ForeignKey(
        Cidade,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="anuncios_origem",
    )
    picos_rota = models.ManyToManyField(
        Pico,
        blank=True,
        related_name="anuncios_trip",
    )
    data_partida = models.DateField(null=True, blank=True)
    duracao_dias = models.PositiveSmallIntegerField(default=1)
    estadia_inclusa = models.BooleanField(default=False)
    alimentacao_inclusa = models.BooleanField(default=False)
    transfer_incluso = models.BooleanField(default=False)
    estadia_resumo = models.CharField(max_length=180, blank=True)
    vagas_disponiveis = models.PositiveSmallIntegerField(null=True, blank=True)
    preco_estimado = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    contato_link = models.CharField(max_length=255, blank=True)
    ativo = models.BooleanField(default=True)
    destaque = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-destaque", "data_partida", "-criado_em"]

    @property
    def contato_rotulo(self) -> str:
        link = (self.contato_link or "").strip()
        lower = link.lower()
        if "instagram.com/" in lower:
            handle = link.rstrip("/").split("/")[-1].split("?")[0]
            return f"Instagram @{handle}" if handle else "Instagram"
        if "wa.me/" in lower or "whatsapp.com" in lower:
            return "WhatsApp"
        return "Falar com organizador"

    @property
    def inclusos_lista(self) -> list[str]:
        itens = []
        if self.estadia_inclusa:
            itens.append("Estadia inclusa")
        if self.alimentacao_inclusa:
            itens.append("Alimentação inclusa")
        if self.transfer_incluso:
            itens.append("Transfer / Van")
        return itens

    def __str__(self) -> str:
        return f"{self.get_categoria_display()} - {self.titulo}"


class PerfilUsuario(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="perfil",
    )
    apelido = models.CharField(max_length=40, blank=True)
    foto = models.ImageField(upload_to=_caminho_avatar_perfil, null=True, blank=True)
    cidade_base = models.ForeignKey(
        Cidade,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="perfis_base",
    )
    modalidade_principal = models.CharField(
        max_length=20,
        choices=ScoreModalidadeHorario.MODALIDADE_CHOICES,
        blank=True,
    )
    bio = models.CharField(max_length=160, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["usuario_id"]

    def __str__(self) -> str:
        return self.nome_publico

    @property
    def nome_publico(self) -> str:
        apelido = (self.apelido or "").strip()
        if apelido:
            return apelido
        nome_completo = (self.usuario.get_full_name() or "").strip()
        return nome_completo or self.usuario.get_username()

    @property
    def perfil_completo(self) -> bool:
        return bool((self.apelido or "").strip())


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def garantir_perfil_usuario(sender, instance, created, **kwargs):
    if created:
        PerfilUsuario.objects.get_or_create(usuario=instance)