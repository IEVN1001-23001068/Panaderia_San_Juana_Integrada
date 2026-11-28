import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import click
from flask import current_app
from sqlalchemy.engine import make_url

from . import one, transaction


def cliente_mysql(programa):
    url = make_url(current_app.config["DATABASE_URL"])
    carpeta = os.getenv("SANJUANA_MYSQL_BIN")
    if carpeta:
        ejecutable = Path(carpeta) / (programa + (".exe" if os.name == "nt" else ""))
        encontrado = str(ejecutable) if ejecutable.is_file() else None
    else:
        encontrado = shutil.which(programa)
        if not encontrado and os.name != "nt":
            instalado = Path("/usr/local/mysql/bin") / programa
            encontrado = str(instalado) if instalado.is_file() else None
    if not encontrado:
        raise click.ClickException(f"Agrega {programa} al PATH o configura SANJUANA_MYSQL_BIN.")
    return encontrado, url


def opciones(path, url):
    def quoted(value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'

    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as archivo:
        archivo.write("[client]\n")
        for key, value in (("host", url.host or "127.0.0.1"), ("port", str(url.port or 3306)),
                           ("user", url.username or ""), ("password", url.password or "")):
            archivo.write(f"{key}={quoted(value)}\n")


def registrar_comandos(app):
    @app.cli.command("respaldar")
    @click.argument("destino", type=click.Path(path_type=Path))
    def respaldar(destino):
        executable, url = cliente_mysql("mysqldump")
        ayuda = subprocess.run([executable, "--no-defaults", "--help"], capture_output=True, check=True).stdout
        extra = ["--skip-masking-policies"] if b"--masking-policies" in ayuda else []
        try:
            with TemporaryDirectory() as tmp:
                credenciales = Path(tmp) / "mysql.cnf"
                opciones(credenciales, url)
                with destino.open("xb") as archivo:
                    try:
                        subprocess.run([executable, f"--defaults-file={credenciales}", "--single-transaction",
                                        "--no-tablespaces", "--set-gtid-purged=OFF", *extra, url.database],
                                       stdout=archivo, check=True)
                    except (OSError, subprocess.CalledProcessError):
                        archivo.close()
                        destino.unlink()
                        raise click.ClickException("MySQL no pudo completar el respaldo.")
        except FileExistsError:
            raise click.ClickException("El archivo ya existe. Elige un nombre nuevo.")
        click.echo(f"Respaldo creado en {destino}.")

    @app.cli.command("restaurar-en-vacia")
    @click.argument("origen", type=click.Path(path_type=Path, exists=True, dir_okay=False))
    def restaurar(origen):
        executable, url = cliente_mysql("mysql")
        with transaction() as db:
            if one(db, """SELECT table_name FROM information_schema.tables
                WHERE table_schema=DATABASE() LIMIT 1"""):
                raise click.ClickException("Configura DATABASE_URL con una base nueva y vacía.")
        with TemporaryDirectory() as tmp:
            credenciales = Path(tmp) / "mysql.cnf"
            opciones(credenciales, url)
            try:
                with origen.open("rb") as archivo:
                    subprocess.run([executable, f"--defaults-file={credenciales}", f"--database={url.database}"],
                                   stdin=archivo, check=True)
            except subprocess.CalledProcessError:
                raise click.ClickException("La restauración falló. Usa una base vacía para reintentar.")
        click.echo("Respaldo restaurado. Verifica los datos antes de usar esta base.")
