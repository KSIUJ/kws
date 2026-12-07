# KWS — KSI Web Services

Hosting stron statycznych dla członków KSI. Django 6.1 + PostgreSQL 17,
zależności zarządzane przez [uv](https://docs.astral.sh/uv/).

## Uruchomienie lokalne

Trzy pliki compose:

| Plik | Do czego |
|---|---|
| `compose.yml` | lokalnie, działa bez `.env` |
| `compose.debug.yml` | nakładka na `compose.yml`: hot reload, debugger, Postgres z hosta |
| `compose.prod.yml` | serwer (wybierany przez `COMPOSE_FILE` w `/opt/kws/.env`) |

### Docker (zalecane)

```bash
docker compose up --build
```

Strona: <http://127.0.0.1:3000/admin/>, login `admin` / hasło `admin`.
Konto tworzy się samo przy pierwszym starcie. `.env` nie jest potrzebny.

### Docker w trybie debug

```bash
docker compose -f compose.yml -f compose.debug.yml up --build
```

- kod jest zamontowany z dysku: zmiana pliku `.py` przeładowuje serwer;
- debugger: w VS Code **Run and Debug → „KWS: attach (Docker)”**, potem
  breakpointy działają normalnie. Po przeładowaniu kodu podłącz go ponownie;
- Postgres z hosta: `127.0.0.1:5433`, użytkownik, hasło i baza: `kws`.

### Bez Dockera (SQLite w `state/dev.sqlite3`)

PowerShell:

```powershell
uv sync
$env:DJANGO_DEBUG = "1"
uv run manage.py migrate
uv run manage.py createsuperuser
uv run manage.py runserver
```

Bash: to samo, z `export DJANGO_DEBUG=1` zamiast `$env:...`.
W VS Code to samo robi konfiguracja „KWS: runserver (lokalnie, SQLite)”.

`DJANGO_DEBUG=1` jest konieczne lokalnie: bez niego aplikacja wymaga
prawdziwego sekretu i `DATABASE_URL`, a ciasteczka sesji działają tylko po HTTPS.

### Testy i lint

```bash
DJANGO_DEBUG=1 uv run manage.py test     # PowerShell: najpierw $env:DJANGO_DEBUG = "1"
uv run ruff check .
uv run ruff format .
```

### Problemy

- **`password authentication failed for user "kws"`**: wolumen bazy powstał
  wcześniej z innym hasłem (Postgres ustawia je tylko przy pierwszym starcie).
  Wyczyść lokalną bazę: `docker compose down -v`.
- **Nie twórz lokalnie `.env` z `.env.example`.** To wzór dla serwera:
  `COMPOSE_FILE=compose.prod.yml` przełączy `docker compose` na konfigurację
  produkcyjną.

Zależności dodaje się przez `uv add <pakiet>` (dev: `uv add --dev <pakiet>`).
`uv.lock` trafia do repo, a obraz Dockera instaluje dokładnie te wersje.

## Jak to stoi na serwerze

Według wzoru aplikacji KSI z adminwiki (`SERVICES/aplikacje-ksi.md`):

```
nginx brzegowy → nginx na VM-ce (kws.internal.ksi.sh) → 127.0.0.1:3000
  docker compose w /opt/kws
    ├─ kws     Django + gunicorn, UID 1001, migracje przy starcie
    └─ kws-db  postgres:17-alpine, bez portów na hoście, wolumen postgres_data
```

Na serwerze, poza gitem: `/opt/kws/.env` (wzór w `.env.example`). Ustawia
on `COMPOSE_FILE=compose.prod.yml`, więc ręczne `docker compose ...` w
`/opt/kws` zawsze używa konfiguracji produkcyjnej.

## Wdrażanie

```bash
scripts/deploy.sh --dry-run   # co pojedzie na serwer
scripts/deploy.sh             # rsync, build, podmiana kontenera, healthcheck
```

Skrypt wdraża tylko czysty `origin/main` (inaczej potrzebne jest `--force`),
sprawdza `.env` na serwerze i cofa obraz aplikacji, jeśli `/healthz` nie
odpowie. Bazy nie restartuje i nie cofa migracji.
