#!/bin/bash
set -euo pipefail
umask 077

export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.11/bin:$PATH"
cd -- "$(dirname -- "$0")"

export SANJUANA_PRESENTACION=1
export SANJUANA_LOCAL_DIR="$PWD/.local/presentacion"
export SANJUANA_MYSQL_PORT=3310
export SANJUANA_APP_PORT=5006
export SANJUANA_VENV="$SANJUANA_LOCAL_DIR/venv"
export SANJUANA_FRONTEND_DIR="$SANJUANA_LOCAL_DIR/web"
export CORS_ORIGINS=''

local_url="http://127.0.0.1:$SANJUANA_APP_PORT"
mysql_bin="${SANJUANA_MYSQL_BIN:-/usr/local/mysql/bin}"
state="$SANJUANA_LOCAL_DIR"
lock="$state/en-curso"
web_pid=''
tunnel_pid=''
awake_pid=''
manage_database=0

fail() {
    printf '\n%s\n' "$1" >&2
    exit 1
}

public_ready() {
    if curl -fsS --max-time 5 "$public_url/api/salud" >/dev/null 2>&1; then
        curl -fsS --max-time 5 "$public_url/manifest.webmanifest" >/dev/null 2>&1
    elif [ "$?" = 6 ]; then
        # A newly created hostname can still be in the local DNS negative cache.
        curl -fsS --fail-early --max-time 8 --doh-url https://dns.google/dns-query \
            "$public_url/api/salud" "$public_url/manifest.webmanifest" >/dev/null 2>&1
    else
        return 1
    fi
}

cleanup() {
    result=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [ -n "$tunnel_pid" ]; then
        kill "$tunnel_pid" 2>/dev/null || true
        wait "$tunnel_pid" 2>/dev/null || true
    fi
    if [ -n "$web_pid" ]; then
        kill -TERM -- "-$web_pid" 2>/dev/null || true
        wait "$web_pid" 2>/dev/null || true
    fi
    if [ "$manage_database" = 1 ] && [ -s "$state/runtime" ]; then
        runtime="$(cat "$state/runtime")"
        if [ -S "$runtime/mysql.sock" ]; then
            "$mysql_bin/mysqladmin" --defaults-file="$state/mysql-admin.cnf" \
                --socket="$runtime/mysql.sock" --connect-timeout=3 shutdown >> "$state/servidor.log" 2>&1 || true
        fi
    fi
    if [ -n "$awake_pid" ]; then
        kill "$awake_pid" 2>/dev/null || true
    fi
    rm -f "$state/enlace.txt"
    rmdir "$lock"
    printf '\nPresentación detenida.\n'
    exit "$result"
}

for dependency in python3 node npm cloudflared; do
    command -v "$dependency" >/dev/null || fail "Falta la herramienta $dependency."
done

mkdir -p "$state"
mkdir "$lock" 2>/dev/null || fail "Ya hay una presentación en curso. Revisa la ventana de Terminal que la inició."
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

for port in "$SANJUANA_MYSQL_PORT" "$SANJUANA_APP_PORT"; do
    if lsof -nP -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1; then
        fail "El puerto $port ya está en uso."
    fi
done
manage_database=1

/usr/bin/caffeinate -i -w "$$" &
awake_pid=$!
printf 'Iniciando la base de demostración y la web…\n'
python3 -c 'import os; os.setsid(); os.execv("/bin/bash", ["/bin/bash", "./iniciar-local.sh"])' \
    </dev/null > "$state/servidor.log" 2>&1 &
web_pid=$!

deadline=$((SECONDS + 600))
until curl -fsS --max-time 3 "$local_url/api/salud" >/dev/null 2>&1 &&
      curl -fsS --max-time 3 "$local_url/manifest.webmanifest" >/dev/null 2>&1; do
    if ! kill -0 "$web_pid" 2>/dev/null || [ "$SECONDS" -ge "$deadline" ]; then
        fail "La web no inició. Revisa $state/servidor.log"
    fi
    sleep 1
done

printf 'Creando el enlace HTTPS…\n'
cloudflared tunnel --config /dev/null --no-autoupdate --url "$local_url" \
    </dev/null > "$state/tunel.log" 2>&1 &
tunnel_pid=$!

deadline=$((SECONDS + 150))
while :; do
    public_url="$(grep -m 1 -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$state/tunel.log" || true)"
    if [ -n "$public_url" ] && public_ready; then
        break
    fi
    if ! kill -0 "$tunnel_pid" 2>/dev/null || [ "$SECONDS" -ge "$deadline" ]; then
        fail "El túnel no respondió. Revisa $state/tunel.log"
    fi
    sleep 2
done

printf '%s\n' "$public_url" > "$state/enlace.txt"
printf '\nEnlace para compartir\n%s\n\nAcceso de personal\n%s/acceso\n' "$public_url" "$public_url"
printf '\nWeb local en esta Mac\n%s/\n' "$local_url"
printf '\nAdministrador de la presentación: admin@sanjuana.test\n'
printf 'Abre este archivo para ver la contraseña de esta instancia:\n%s\n' "$state/acceso-demo.txt"
printf 'Usa esa contraseña para el enlace HTTPS y para el puerto %s. El puerto 5003 tiene sus propias credenciales.\n' "$SANJUANA_APP_PORT"
printf '\nMantén esta ventana abierta. Para cerrar la presentación, presiona Control+C.\n'

while kill -0 "$web_pid" 2>/dev/null && kill -0 "$tunnel_pid" 2>/dev/null; do
    sleep 2
done
fail "Se detuvo la web o el túnel. Revisa los registros de $state"
