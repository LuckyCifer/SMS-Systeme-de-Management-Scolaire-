#!/bin/sh
set -e

python manage.py migrate --noinput
# Table du cache Django (compteurs des tentatives de connexion) ; sans effet si elle existe.
python manage.py createcachetable

# Hors développement : fichiers statiques (admin, Swagger) rassemblés pour whitenoise.
if [ "$DEBUG" != "True" ]; then
  python manage.py collectstatic --noinput >/dev/null
fi

if [ "$SEED_DEMO" = "true" ]; then
  python manage.py seed_demo
fi

exec "$@"
