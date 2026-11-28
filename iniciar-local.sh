#!/usr/bin/env bash
# Instalación y arranque de una instancia de demostración independiente para macOS.
set -euo pipefail
umask 077

cd -- "$(dirname -- "$0")"
project="$PWD"
local_dir="${SANJUANA_LOCAL_DIR:-$project/.local}"
mysql_bin="${SANJUANA_MYSQL_BIN:-/usr/local/mysql/bin}"
mysql_port="${SANJUANA_MYSQL_PORT:-3308}"
app_port="${SANJUANA_APP_PORT:-5003}"
venv="${SANJUANA_VENV:-$project/backend/.venv}"

for dependency in "$mysql_bin/mysqld" "$mysql_bin/mysql" "$mysql_bin/mysqladmin"; do
    if [ ! -x "$dependency" ]; then
        echo "MySQL Server no está disponible. Configura SANJUANA_MYSQL_BIN con la ruta a sus binarios." >&2
        exit 1
    fi
done
mkdir -p "$local_dir"
if [ ! -e "$local_dir/config" ]; then
    database_password="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
    root_password="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
    admin_password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')"
    {
        printf 'DATABASE_URL=mysql+pymysql://sanjuana:%s@127.0.0.1:%s/san_juana\n' "$database_password" "$mysql_port"
        printf 'DEMO_ADMIN_PASSWORD=%s\n' "$admin_password"
    } > "$local_dir/config"
    cat > "$local_dir/mysql-init.sql" <<SQL
ALTER USER 'root'@'localhost' IDENTIFIED BY '$root_password';
CREATE DATABASE IF NOT EXISTS san_juana CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS 'sanjuana'@'127.0.0.1' IDENTIFIED BY '$database_password';
GRANT ALL ON san_juana.* TO 'sanjuana'@'127.0.0.1';
SQL
    {
        printf '[client]\nuser=root\npassword=%s\n' "$root_password"
    } > "$local_dir/mysql-admin.cnf"
    {
        printf 'Correo: admin@sanjuana.test\n'
        printf 'Contraseña: %s\n' "$admin_password"
    } > "$local_dir/acceso-demo.txt"
fi

set -a
source "$local_dir/config"
set +a

if [ ! -d "$local_dir/mysql/system" ] && [ ! -d "$local_dir/mysql/mysql" ]; then
    "$mysql_bin/mysqld" --no-defaults --initialize-insecure \
        --datadir="$local_dir/mysql" --log-error="$local_dir/mysql.log"
fi

if [ -f "$local_dir/runtime" ]; then
    runtime="$(cat "$local_dir/runtime")"
else
    runtime=''
fi
if [ -z "$runtime" ] || ! "$mysql_bin/mysqladmin" --defaults-file="$local_dir/mysql-admin.cnf" \
      --socket="$runtime/mysql.sock" status >/dev/null 2>&1; then
    if lsof -nP -iTCP:"$mysql_port" -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo "El puerto local $mysql_port está ocupado. Detén esa instancia o usa tu base de datos con los pasos manuales del README." >&2
        exit 1
    fi
    runtime="$(mktemp -d /tmp/sanjuana-db.XXXXXX)"
    printf '%s\n' "$runtime" > "$local_dir/runtime"
    init_args=()
    if [ -f "$local_dir/mysql-init.sql" ]; then
        init_args+=(--init-file="$local_dir/mysql-init.sql")
    fi
    "$mysql_bin/mysqld" --no-defaults --mysqlx=0 --bind-address=127.0.0.1 --port="$mysql_port" \
        --datadir="$local_dir/mysql" --socket="$runtime/mysql.sock" \
        --pid-file="$runtime/mysql.pid" --log-error="$local_dir/mysql.log" \
        ${init_args[@]+"${init_args[@]}"} --daemonize
    if [ -f "$local_dir/mysql-init.sql" ]; then
        unlink "$local_dir/mysql-init.sql"
    fi
fi

cd "$project/backend"
if [ ! -x "$venv/bin/flask" ]; then
    python3 -m venv "$venv"
fi
if [ "${SANJUANA_PRESENTACION:-0}" = 1 ]; then
    if ! cmp -s requirements.txt "$venv/requisitos-instalados.txt" || [ ! -x "$venv/bin/waitress-serve" ]; then
        "$venv/bin/pip" install -r requirements.txt 'waitress==3.0.2'
        cp requirements.txt "$venv/requisitos-instalados.txt"
    fi
else
    "$venv/bin/pip" install -r requirements.txt
fi
"$venv/bin/flask" --app app migrar
"$venv/bin/flask" --app app datos-demo
"$venv/bin/flask" --app app acceso-demo

cd "$project/frontend"
if [ ! -d node_modules/@angular/core ]; then
    npm ci
fi
if [ -n "${SANJUANA_FRONTEND_DIR:-}" ]; then
    npm run build -- --output-path "$SANJUANA_FRONTEND_DIR"
else
    npm run build
fi

cd "$project/backend"
printf 'Tienda: http://localhost:%s/\nCredenciales locales: %s\n' "$app_port" "$local_dir/acceso-demo.txt"
if [ "${SANJUANA_PRESENTACION:-0}" = 1 ]; then
    exec "$venv/bin/waitress-serve" --listen="127.0.0.1:$app_port" --call app:create_app
fi
exec "$venv/bin/flask" --app app run --host 127.0.0.1 --port "$app_port"
