# syntax=docker/dockerfile:1
#
# Etapy:
#   build    zależności produkcyjne z uv.lock + collectstatic
#   dev      wszystkie zależności (z grupą dev, m.in. debugpy); używa go compose.debug.yml
#   runtime  obraz produkcyjny (domyślny, bo jest ostatni)
#
# Środowisko wirtualne leży w /opt/venv, a nie w /app/.venv: w trybie debug
# katalog /app jest zamontowany z hosta i przykryłby venv z obrazu.

# --- base --------------------------------------------------------------------
FROM python:3.13-slim AS base

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Konwencja aplikacji KSI: kontener działa jako UID 1001.
RUN groupadd --gid 1001 app \
 && useradd --uid 1001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

# --- build -------------------------------------------------------------------
FROM base AS build

# Najpierw same zależności: ta warstwa przebudowuje się tylko po zmianie uv.lock.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# collectstatic nie potrzebuje bazy ani prawdziwego sekretu.
RUN DJANGO_SECRET_KEY=build-only DATABASE_URL=sqlite:///:memory: \
    python manage.py collectstatic --noinput

# --- dev ---------------------------------------------------------------------
FROM base AS dev

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project

COPY . /app

# Katalog na pliki stron. W compose jest tu wolumen, który przy pierwszym użyciu
# dziedziczy właściciela z obrazu (UID 1001), więc aplikacja może do niego pisać.
RUN mkdir -p /app/state/sites && chown -R 1001:1001 /app/state

USER 1001
EXPOSE 3000 5678
ENTRYPOINT ["sh", "/app/docker-entrypoint.sh"]
CMD ["python", "manage.py", "runserver", "0.0.0.0:3000"]

# --- runtime -----------------------------------------------------------------
FROM base AS runtime

# Kod i venv należą do roota: aplikacja może je czytać, ale nie zmieniać.
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app /app

# Katalog na pliki stron. W compose jest tu wolumen, który przy pierwszym użyciu
# dziedziczy właściciela z obrazu (UID 1001), więc aplikacja może do niego pisać.
RUN mkdir -p /app/state/sites && chown -R 1001:1001 /app/state

USER 1001
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/healthz', timeout=3)"]

# Przez `sh`, żeby nie zależeć od bitu wykonywalności (repo bywa klonowane na Windowsie).
ENTRYPOINT ["sh", "/app/docker-entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:3000", "--workers", "3", "--access-logfile", "-"]
