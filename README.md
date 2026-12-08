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

- panel: <http://127.0.0.1:3000/>, login `admin` / hasło `admin`
  (konto tworzy się samo przy pierwszym starcie, `.env` nie jest potrzebny);
- strony członków: <http://personal.localhost:8080/SLUG/> (lokalny odpowiednik
  `personal.ksi.sh/SLUG/`), serwowane przez kontener `kws-sites` (nginx).
  Przeglądarki kierują `*.localhost` na `127.0.0.1` bez wpisów w `hosts`.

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

Testy są w katalogu `tests/` (`test_storage.py`: złośliwe ZIP-y, `test_deploy.py`:
wersje i symlink, `test_views.py`: panel, `test_core.py`: start i healthcheck).

```bash
DJANGO_DEBUG=1 uv run manage.py test                      # PowerShell: najpierw $env:DJANGO_DEBUG = "1"
DJANGO_DEBUG=1 uv run manage.py test tests.test_storage   # jeden plik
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

## Strony członków (PoC)

Zalogowany użytkownik zakłada stronę (`/panel/`), wgrywa ZIP ze zbudowaną
stroną i dostaje ją pod `https://personal.ksi.sh/<slug>/` (lokalnie
`http://personal.localhost:8080/<slug>/`). Każde wgranie
to nowa wersja (`Deployment`). Starsze można przywrócić jednym kliknięciem.
Na razie konta zakłada admin w panelu admina. Logowanie kontem KSI (Keycloak,
`ksi-oidc-django`) dojdzie później.

| Plik | Co robi |
|---|---|
| `sites/models.py` | `Site` (slug = pierwszy segment ścieżki, właściciel, aktywna wersja), `Deployment` (wersja, status, rozmiar) |
| `sites/storage.py` | bezpieczne rozpakowanie ZIP-a i atomowa podmiana aktywnej wersji |
| `sites/services.py` | wdrożenie, przywrócenie wersji, usuwanie starych wersji |
| `nginx/personal.local.conf` | serwowanie stron lokalnie (kontener `sites`) |
| `core/static/kws/ksi.css` | design system KSI, kopia 1:1 z [KSIUJ/design](https://github.com/KSIUJ/design) (zmiany wspólnego stylu idą najpierw tam) |
| `core/static/kws/kws.css` | dodatki KWS na tokenach z `ksi.css` |

Pliki na dysku (`KWS_SITES_ROOT`, lokalnie wolumen `sites_data`):

```
<slug>/deployments/<id>/              rozpakowana wersja
<slug>/current -> deployments/<id>    względny symlink, podmieniany atomowo
```

Nginx serwuje `<slug>/current/`, więc podmiana symlinka natychmiast publikuje
nową wersję, a odwiedzający nigdy nie widzą strony w połowie wgranej.

### Bezpieczeństwo

- **Rozpakowywanie** (`sites/storage.py`, testy w `tests/test_storage.py`):
  - odrzuca `..`, ścieżki bezwzględne, `\`, symlinki i zaszyfrowane wpisy;
  - limity: ZIP 50 MB, strona po rozpakowaniu 100 MB (liczone na prawdziwych
    bajtach, więc zip bomba nie przejdzie), 5000 plików;
  - przyjmuje tylko listę dozwolonych rozszerzeń (HTML, CSS, JS, obrazy, fonty,
    PDF), wymaga `index.html`;
  - rozpakowuje do katalogu tymczasowego, a przy błędzie nic nie zostaje na dysku.
- **Serwowanie**: tylko nginx z wolumenu w trybie read-only, `disable_symlinks`,
  bez `autoindex`, `X-Content-Type-Options: nosniff`. Nic nie wykonuje się po
  stronie serwera.
- **Izolacja stron**: opisana niżej.

### Izolacja stron (CSP sandbox)

Strony członków to niezaufany JavaScript, a wszystkie leżą na jednym hoście
`personal.ksi.sh`. Ścieżka (`/ala/`, `/bob/`) nie jest granicą bezpieczeństwa:
bez dodatkowej ochrony JS Ali miałby dostęp do DOM-u, ciasteczek i
`localStorage` strony Boba.

Dlatego nginx dodaje do każdej odpowiedzi strony:

```
Content-Security-Policy: sandbox allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-modals allow-downloads
Access-Control-Allow-Origin: *
```

- `sandbox` **bez `allow-same-origin`** daje dokumentowi unikalny, pusty
  (opaque) origin `null`. Strona nie ma ciasteczek, `localStorage`,
  IndexedDB ani service workerów i nie ma dostępu do innych stron (także w
  iframe). Flagi `allow-*` przywracają JS, formularze, nowe karty bez
  sandboxa, `alert` i pobieranie plików.
- Nagłówek ustawia nginx, a `sandbox` nie działa w `<meta>`, więc użytkownik
  nie może go zdjąć ani poluzować.
- `Access-Control-Allow-Origin: *` jest potrzebny, bo dla dokumentu z originem
  `null` nawet jego własne moduły JS, fonty i `fetch()` są cross-origin.
  Treść jest publiczna, a `*` nigdy nie przepuszcza ciasteczek.
- Panel jest na innym hoście (`kws.ksi.sh`), ale w tej samej *site* `ksi.sh`.
  Ciasteczka panelu mają więc prefiks `__Host-` (poza DEBUG). Przeglądarka nie
  przyjmie takiego ciasteczka ustawionego z innej subdomeny, co blokuje
  podrzucenie sesji lub tokenu CSRF (cookie tossing).

Koszty dla użytkowników (opisane też w panelu przy uploadzie):
- brak `localStorage` i ciasteczek: nie zadziałają np. PWA ani zapamiętany motyw;
- strona działa pod `/<slug>/`, więc potrzebne są ścieżki względne albo
  ustawiona ścieżka bazowa (Vite `base`, Astro `base`, Hugo `baseURL`).

### Czego jeszcze brakuje do produkcji

- logowania kontem KSI (OIDC);
- vhosta `personal.ksi.sh` na nginxie brzegowym (jeden zwykły certyfikat) i
  konfiguracji nginxa na VM-ce (odpowiednik `nginx/personal.local.conf`);
- sprawdzenia, czy inne usługi KSI nie ustawiają ciasteczek z `Domain=ksi.sh`
  bez `HttpOnly`: JS na `personal.ksi.sh` jest w sandboxie, ale to druga linia
  obrony;
- montowania `state/sites` w `compose.prod.yml` i `client_max_body_size` na
  nginxach przed aplikacją;
- tokenów API do wgrywania z CI (np. GitHub Actions);
- usuwania stron (dziś tylko przez admina, a pliki zostają na dysku).
