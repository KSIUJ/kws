from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse

# Slug to pierwszy segment ścieżki strony (personal.ksi.sh/<slug>/): małe litery, cyfry
# i myślniki, 3–40 znaków, bez myślnika na początku i końcu. Ten sam wzorzec jest w nginxie.
SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$"

# Nazwy zarezerwowane dla usług i ścieżek panelu ("new" koliduje z /panel/new/).
RESERVED_SLUGS = frozenset({"admin", "api", "auth", "kws", "mail", "new", "static", "www"})


def validate_not_reserved(value: str) -> None:
    if value in RESERVED_SLUGS:
        raise ValidationError("Ta nazwa jest zarezerwowana.")


class Site(models.Model):
    slug = models.CharField(
        "adres",
        max_length=40,
        unique=True,
        help_text="Część adresu strony: personal.ksi.sh/<adres>/. Nie da się go później zmienić.",
        validators=[
            RegexValidator(
                SLUG_PATTERN,
                "Od 3 do 40 znaków: małe litery, cyfry i myślniki (nie na początku ani na końcu).",
            ),
            validate_not_reserved,
        ],
    )
    # PROTECT: usunięcie konta nie może po cichu zostawić plików strony bez właściciela.
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sites", verbose_name="właściciel"
    )
    created_at = models.DateTimeField("utworzona", auto_now_add=True)
    active_deployment = models.ForeignKey(
        "Deployment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="aktywna wersja",
    )

    class Meta:
        ordering = ("slug",)
        verbose_name = "strona"
        verbose_name_plural = "strony"

    def __str__(self) -> str:
        return self.slug

    def get_absolute_url(self) -> str:
        return reverse("sites:detail", args=[self.slug])

    @property
    def public_url(self) -> str:
        return settings.KWS_SITES_URL.format(slug=self.slug)


class Deployment(models.Model):
    """Jedna wgrana wersja strony. Pliki: KWS_SITES_ROOT/<slug>/deployments/<id>/."""

    class Status(models.TextChoices):
        PROCESSING = "processing", "w trakcie"
        READY = "ready", "gotowa"
        FAILED = "failed", "odrzucona"
        PRUNED = "pruned", "usunięta (stara)"

    site = models.ForeignKey(
        Site, on_delete=models.CASCADE, related_name="deployments", verbose_name="strona"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
        verbose_name="wgrał(a)",
    )
    created_at = models.DateTimeField("wgrana", auto_now_add=True)
    status = models.CharField("status", max_length=20, choices=Status.choices, default=Status.PROCESSING)
    file_count = models.PositiveIntegerField("liczba plików", default=0)
    size_bytes = models.PositiveBigIntegerField("rozmiar", default=0)
    error = models.TextField("błąd", blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "wersja"
        verbose_name_plural = "wersje"

    def __str__(self) -> str:
        return f"{self.site.slug} #{self.pk}"
