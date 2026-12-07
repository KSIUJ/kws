#!/bin/sh
# Migracje przed startem serwera: compose czeka na zdrową bazę (depends_on),
# więc tutaj baza już przyjmuje połączenia. Nieudana migracja zatrzymuje
# start kontenera, a scripts/deploy.sh wtedy cofa wdrożenie.
set -e

python manage.py migrate --noinput

# Konto admina dla lokalnego środowiska (compose.yml ustawia admin/admin).
# Tylko w trybie DEBUG: na serwerze ten blok nigdy się nie wykona.
case "$(echo "${DJANGO_DEBUG:-0}" | tr '[:upper:]' '[:lower:]')" in
  1|true|yes|on)
    if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
      python manage.py shell -v 0 -c "
import os
from django.contrib.auth import get_user_model
User = get_user_model()
name = os.environ['DJANGO_SUPERUSER_USERNAME']
if not User.objects.filter(username=name).exists():
    User.objects.create_superuser(name, os.environ.get('DJANGO_SUPERUSER_EMAIL', ''), os.environ['DJANGO_SUPERUSER_PASSWORD'])
    print(f'Utworzono lokalne konto admina: {name}')
"
    fi
    ;;
esac

exec "$@"
