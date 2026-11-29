#!/bin/sh
set -eu

: "${DATABASE_URL:?Configura la conexión privada a MySQL en DATABASE_URL.}"
: "${DEMO_ADMIN_PASSWORD:?Configura DEMO_ADMIN_PASSWORD como variable privada.}"
case "$DATABASE_URL" in
    mysql://*) export DATABASE_URL="mysql+pymysql://${DATABASE_URL#mysql://}" ;;
esac

flask --app app migrar
flask --app app datos-demo
flask --app app acceso-demo
exec waitress-serve --listen="0.0.0.0:${PORT:-8080}" --call app:create_app
