import os

import click
from werkzeug.security import generate_password_hash

from core import ADMIN
from database import one, run, transaction


def registrar_cli(app):
    @app.cli.command("acceso-demo")
    def demo_account():
        secret = os.environ.get("DEMO_ADMIN_PASSWORD", "")
        if len(secret) < 12:
            raise click.ClickException("Define DEMO_ADMIN_PASSWORD para crear esta cuenta local.")
        with transaction() as db:
            if not one(db, "SELECT id FROM usuarios WHERE correo='admin@sanjuana.test'"):
                run(db, """INSERT INTO usuarios (nombre,correo,rol,clave)
                    VALUES ('Administración','admin@sanjuana.test',:rol,:clave)""",
                    rol=ADMIN, clave=generate_password_hash(secret))

    @app.cli.command("crear-admin")
    @click.option("--correo", prompt=True)
    @click.option("--nombre", prompt=True)
    @click.password_option("--clave")
    def create_admin(correo, nombre, clave):
        if not 12 <= len(clave) <= 128 or clave != clave.strip():
            raise click.ClickException("Usa de 12 a 128 caracteres, sin espacios en los extremos.")
        with transaction() as db:
            run(db, "INSERT INTO usuarios (nombre,correo,rol,clave) VALUES (:nombre,:correo,:rol,:clave)",
                nombre=nombre.strip(), correo=correo.strip().lower(), rol=ADMIN, clave=generate_password_hash(clave))
        click.echo("Cuenta administrativa creada.")
