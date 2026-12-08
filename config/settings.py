"""Ustawienia KWS. Wszystko, co różni się między środowiskami, pochodzi ze
zmiennych środowiskowych (na serwerze: /opt/kws/.env, wzór w .env.example)."""

import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Brak DJANGO_SECRET_KEY (poza trybem DEBUG jest wymagany).")
    SECRET_KEY = "dev-only-insecure-key"

# 127.0.0.1 i localhost są zawsze dozwolone: z nich przychodzi healthcheck
# Dockera (HEALTHCHECK w Dockerfile) i nginx na VM-ce (proxy_pass http://127.0.0.1:3000).
ALLOWED_HOSTS = [*env_list("DJANGO_ALLOWED_HOSTS"), "127.0.0.1", "localhost"]
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "sites",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.kws",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Produkcja: Postgres z compose.yml (DATABASE_URL ustawia compose).
# Lokalnie bez Dockera, w trybie DEBUG: SQLite w state/.
_database_url = os.environ.get("DATABASE_URL")
if not _database_url:
    if not DEBUG:
        raise ImproperlyConfigured("Brak DATABASE_URL (poza trybem DEBUG jest wymagany).")
    (BASE_DIR / "state").mkdir(exist_ok=True)
    _database_url = f"sqlite:///{BASE_DIR / 'state' / 'dev.sqlite3'}"
DATABASES = {"default": dj_database_url.parse(_database_url, conn_max_age=60, conn_health_checks=True)}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pl"
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
# Testy działają z DEBUG=False i bez collectstatic, więc bez manifestu {% static %}
# rzuciłby błędem. Hashowanie nazw sprawdza CI w jobie docker (collectstatic w obrazie).
if sys.argv[1:2] == ["test"]:
    STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Na razie zwykłe logowanie Django (konta zakłada admin). Logowanie przez Keycloak dojdzie później.
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "sites:dashboard"
LOGOUT_REDIRECT_URL = "home"

# Strony członków. Pliki: <KWS_SITES_ROOT>/<slug>/{deployments/<id>/, current}, serwuje je nginx.
KWS_SITES_ROOT = Path(os.environ.get("KWS_SITES_ROOT", BASE_DIR / "state" / "sites"))
# Publiczny adres strony; {slug} zostanie podmieniony. Na serwerze: https://personal.ksi.sh/{slug}/.
# Wszystkie strony są na jednym hoście, izoluje je nagłówek CSP sandbox z nginxa (patrz README).
KWS_SITES_URL = os.environ.get("KWS_SITES_URL", "http://personal.localhost:8080/{slug}/")
KWS_MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # wgrany ZIP
KWS_MAX_SITE_BYTES = 100 * 1024 * 1024  # strona po rozpakowaniu
KWS_MAX_FILES = 5000
KWS_MAX_SITES_PER_USER = 3
KWS_KEEP_DEPLOYMENTS = 5  # gotowe wersje trzymane na dysku (łącznie z aktywną)

# Aplikacja stoi za nginxem brzegowym i nginxem na VM-ce, które kończą TLS.
# Przekierowanie na HTTPS robią one, nie Django (healthcheck idzie po HTTP).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # Prefiks __Host-: przeglądarka nie przyjmie takiego ciasteczka ustawionego z innej
    # subdomeny ksi.sh (np. przez JS na personal.ksi.sh), więc nie da się podrzucić
    # panelowi własnej sesji ani tokenu CSRF (cookie tossing). Wymaga HTTPS, stąd poza DEBUG.
    SESSION_COOKIE_NAME = "__Host-sessionid"
    CSRF_COOKIE_NAME = "__Host-csrftoken"

# HSTS (W004) i przekierowanie na HTTPS (W008) ustawia brzeg (Cloudflare,
# nginx). Włączone tutaj przekierowywałoby też healthcheck po HTTP.
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
}
