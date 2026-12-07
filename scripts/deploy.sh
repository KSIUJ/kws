#!/usr/bin/env bash
# Wdraża KWS na VM-kę według wzoru aplikacji KSI (adminwiki:
# SERVICES/aplikacje-ksi.md): kopiuje kod rsynciem do /opt/kws, buduje nowy
# obraz obok działającego kontenera, podmienia kontener `web` i sprawdza
# /healthz. Jeśli nowy kontener nie wstanie, wraca do poprzedniego obrazu.
#
#   scripts/deploy.sh              # z pytaniem o potwierdzenie
#   scripts/deploy.sh -y           # bez pytania
#   scripts/deploy.sh --dry-run    # pokaż, co zostałoby skopiowane
#   scripts/deploy.sh --force      # pozwól wdrożyć coś innego niż czysty origin/main
#
# Zmienne: KSI_HOST (alias SSH), KSI_DEST, KSI_IMAGE, KSI_CONTAINER, KSI_PORT
#
# Baza (kontener kws-db) nie jest restartowana. Rollback cofa tylko obraz
# aplikacji, nie migracje: migracja, która usuwa albo zmienia kolumny, może
# sprawić, że stary obraz też nie zadziała. Takie migracje wdrażaj ostrożnie
# i z kopią bazy.
set -euo pipefail
cd "$(dirname "$0")/.."

HOST="${KSI_HOST:-ksi-kws}"
DEST="${KSI_DEST:-/opt/kws}"
IMAGE="${KSI_IMAGE:-ksi/kws:latest}"
CONTAINER="${KSI_CONTAINER:-kws}"
PORT="${KSI_PORT:-3000}"
ASSUME_YES=0
DRY_RUN=0
FORCE=0

for arg in "$@"; do
  case "$arg" in
    -y|--yes)     ASSUME_YES=1 ;;
    -n|--dry-run) DRY_RUN=1 ;;
    -f|--force)   FORCE=1 ;;
    *) echo "Nieznany argument: $arg" >&2; exit 2 ;;
  esac
done

# Na produkcję jedzie to, co jest na main, a nie stan czyjegoś dysku.
if [[ $FORCE -eq 0 && $DRY_RUN -eq 0 ]]; then
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "Drzewo robocze ma niezacommitowane zmiany. Zacommituj je albo użyj --force." >&2
    exit 1
  fi
  git fetch -q origin main
  if [[ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]]; then
    echo "HEAD ($(git rev-parse --short HEAD)) to nie origin/main ($(git rev-parse --short origin/main))." >&2
    echo "Wdrażaj zmergowany main albo użyj --force." >&2
    exit 1
  fi
fi

# .env, certs/ i state/ żyją wyłącznie na serwerze. Wykluczenie chroni je też
# przed --delete: rsync nie kasuje po stronie odbiorcy tego, co wykluczone.
# Kolejność ma znaczenie: rsync bierze pierwszą pasującą regułę.
EXCLUDES=(
  --include=.env.example
  --exclude=.git
  --exclude=.venv
  --exclude=.ruff_cache
  --exclude=__pycache__
  --exclude=staticfiles/
  --exclude=.env
  "--exclude=.env.*"
  --exclude=certs/
  --exclude=state/
)

echo "Cel:    $HOST:$DEST"
echo "Wersja: $(git rev-parse --short HEAD)$([[ -n "$(git status --porcelain)" ]] && echo ' (+ niezacommitowane zmiany)')"
echo "Obraz:  $IMAGE (stary zostanie usunięty po udanym starcie)"
echo "Zostaje nietknięte: $DEST/.env, $DEST/certs/, $DEST/state/, wolumen bazy"

if [[ $DRY_RUN -eq 1 ]]; then
  echo
  echo "--- rsync --dry-run ---"
  rsync -az --delete --dry-run --itemize-changes "${EXCLUDES[@]}" ./ "$HOST:$DEST/"
  exit 0
fi

echo
echo "Sprawdzam konfigurację na hoście…"
ssh "$HOST" bash -s -- "$DEST" <<'PREFLIGHT'
set -euo pipefail
DEST="$1"
missing=0
[[ -f "$DEST/.env" ]] || { echo "BRAK: $DEST/.env (wzór: .env.example)" >&2; exit 1; }

env_value() { sed -n "s/^$1=//p" "$DEST/.env" | tail -1 | sed 's/^["'\'']//; s/["'\'']$//'; }

# Bez tego ręczne `docker compose up` w $DEST uruchomiłoby lokalny compose.yml
# (DEBUG, jawne hasła, konto admin/admin).
if [[ "$(env_value COMPOSE_FILE)" != "compose.prod.yml" ]]; then
  echo "BŁĄD: w $DEST/.env brakuje COMPOSE_FILE=compose.prod.yml" >&2; missing=1
fi
if [[ -n "$(env_value DJANGO_SUPERUSER_PASSWORD)" ]]; then
  echo "BŁĄD: DJANGO_SUPERUSER_PASSWORD w $DEST/.env — to ustawienie tylko do pracy lokalnej" >&2; missing=1
fi

for var in DJANGO_SECRET_KEY DJANGO_ALLOWED_HOSTS POSTGRES_PASSWORD; do
  [[ -n "$(env_value "$var")" ]] || { echo "BRAK: $var w $DEST/.env" >&2; missing=1; }
done

secret="$(env_value DJANGO_SECRET_KEY)"
if [[ "$secret" == "zmien-mnie" || ${#secret} -lt 40 ]]; then
  echo "BŁĄD: DJANGO_SECRET_KEY z .env.example albo krótszy niż 40 znaków (openssl rand -base64 48)" >&2; missing=1
fi
pg="$(env_value POSTGRES_PASSWORD)"
if [[ "$pg" == "zmien-mnie" || ${#pg} -lt 24 ]]; then
  echo "BŁĄD: POSTGRES_PASSWORD z .env.example albo za krótkie (openssl rand -hex 32)" >&2; missing=1
elif [[ ! "$pg" =~ ^[A-Za-z0-9_-]+$ ]]; then
  echo "BŁĄD: POSTGRES_PASSWORD ma znaki specjalne, które zepsują DATABASE_URL (openssl rand -hex 32)" >&2; missing=1
fi
case "$(env_value DJANGO_DEBUG | tr '[:upper:]' '[:lower:]')" in
  1|true|yes|on) echo "BŁĄD: DJANGO_DEBUG włączony na serwerze" >&2; missing=1 ;;
esac

[[ $missing -eq 0 ]] || { echo "Popraw powyższe i uruchom ponownie." >&2; exit 1; }
echo "  .env w porządku"
PREFLIGHT

if [[ $ASSUME_YES -eq 0 ]]; then
  echo
  read -r -p "Kontynuować? [t/N] " ans
  [[ "$ans" == "t" || "$ans" == "T" ]] || { echo "Przerwano."; exit 1; }
fi

echo
echo "Kopiuję kod…"
rsync -az --delete --stats "${EXCLUDES[@]}" ./ "$HOST:$DEST/" | tail -12

echo
echo "Buduję nowy obraz (stary kontener działa dalej)…"
ssh "$HOST" bash -s -- "$DEST" "$IMAGE" "$CONTAINER" "$PORT" <<'REMOTE'
set -euo pipefail
DEST="$1"; IMAGE="$2"; CONTAINER="$3"; PORT="$4"
cd "$DEST"

# Obraz, na którym stoi kontener, zapamiętany przed budowaniem: za chwilę tag
# :latest wskaże nowy obraz, a to jest jedyna droga powrotu.
PREVIOUS="$(docker inspect -f '{{.Image}}' "$CONTAINER" 2>/dev/null || true)"

docker compose -f compose.prod.yml build web

echo "Podmieniam kontener…"
# Baza wstaje, jeśli nie działa, ale nie jest restartowana.
docker compose -f compose.prod.yml up -d --no-build --remove-orphans

ok=0
code=""
for _ in $(seq 1 30); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://127.0.0.1:$PORT/healthz" || echo 000)"
  [[ "$code" == "200" ]] && { ok=1; break; }
  sleep 2
done

if [[ $ok -eq 1 ]]; then
  echo "  /healthz -> 200"
  docker image prune -f >/dev/null || true
  docker compose -f compose.prod.yml ps
  exit 0
fi

echo "Nowy kontener nie odpowiada (ostatni status: ${code:-brak}). Ostatnie logi:" >&2
docker compose -f compose.prod.yml logs --tail=40 web >&2 || true
if [[ -n "$PREVIOUS" ]]; then
  echo "Wracam do poprzedniego obrazu…" >&2
  docker tag "$PREVIOUS" "$IMAGE"
  docker compose -f compose.prod.yml up -d --no-build web
else
  echo "Brak poprzedniego obrazu (pierwsze wdrożenie?) — nie ma do czego wrócić." >&2
fi
exit 1
REMOTE
