"""Prepara y ejecuta la demostración con un MySQL local en Windows."""
import getpass
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from urllib.parse import quote
import venv


PROYECTO = Path(__file__).resolve().parent
BACKEND = PROYECTO / "backend"
LOCAL = PROYECTO / ".local"
CORREO = "admin@sanjuana.test"


def preparar_entorno():
    entorno = BACKEND / ".venv-windows"
    python = entorno / "Scripts" / "python.exe"
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(entorno)
    dependencias = (BACKEND / "requirements.txt").read_bytes()
    marca = entorno / "dependencias-instaladas.txt"
    if not marca.exists() or marca.read_bytes() != dependencias:
        subprocess.run([str(python), "-m", "pip", "install", "-r", str(BACKEND / "requirements.txt")], check=True)
        marca.write_bytes(dependencias)
    return python


def ejecutar():
    import pymysql

    LOCAL.mkdir(exist_ok=True)
    archivo = LOCAL / "windows.json"
    if not archivo.exists():
        puerto = int(input("Puerto del servidor MySQL [3306]: ").strip() or "3306")
        usuario = input("Usuario de administración de MySQL [root]: ").strip() or "root"
        clave = getpass.getpass("Contraseña de MySQL: ")
        sufijo = secrets.token_hex(4)
        configuracion = {
            "puerto": puerto,
            "base": f"san_juana_demo_{sufijo}",
            "usuario": f"sj_demo_{sufijo}",
            "clave": secrets.token_hex(24),
            "acceso": secrets.token_urlsafe(18),
        }
        base, cuenta = configuracion["base"], configuracion["usuario"]
        with pymysql.connect(host="127.0.0.1", port=puerto, user=usuario, password=clave, autocommit=True) as db:
            with db.cursor() as cursor:
                cursor.execute(f"CREATE DATABASE `{base}` CHARACTER SET utf8mb4")
                cursor.execute(f"CREATE USER '{cuenta}'@'127.0.0.1' IDENTIFIED BY %s", (configuracion["clave"],))
                cursor.execute(f"GRANT ALL ON `{base}`.* TO '{cuenta}'@'127.0.0.1'")
        archivo.write_text(json.dumps(configuracion), encoding="utf-8")
    else:
        configuracion = json.loads(archivo.read_text(encoding="utf-8"))

    acceso = LOCAL / "acceso-demo.txt"
    acceso.write_text(f"Correo: {CORREO}\nContraseña: {configuracion['acceso']}\n", encoding="utf-8")
    url = "mysql+pymysql://{usuario}:{clave}@127.0.0.1:{puerto}/{base}".format(
        **(configuracion | {"clave": quote(configuracion["clave"], safe="")})
    )
    entorno = os.environ | {"DATABASE_URL": url, "DEMO_ADMIN_PASSWORD": configuracion["acceso"]}
    flask = [sys.executable, "-m", "flask", "--app", "app"]
    for comando in ("migrar", "datos-demo", "acceso-demo"):
        subprocess.run(flask + [comando], cwd=BACKEND, env=entorno, check=True)
    print("Abrir http://localhost:5003/  |  Personal: http://localhost:5003/acceso", flush=True)
    print(f"Credenciales de demostración en {acceso}", flush=True)
    subprocess.run(flask + ["run", "--host", "127.0.0.1", "--port", "5003"],
                   cwd=BACKEND, env=entorno, check=True)


if __name__ == "__main__":
    try:
        if "--entorno-listo" in sys.argv:
            ejecutar()
        elif sys.platform == "win32" and sys.version_info >= (3, 11):
            subprocess.run([str(preparar_entorno()), __file__, "--entorno-listo"], check=True)
        else:
            sys.exit("Este iniciador requiere Windows y Python 3.11 o posterior.")
    except KeyboardInterrupt:
        pass
    except Exception as error:
        sys.exit(f"No se pudo iniciar San Juana. {error}")
