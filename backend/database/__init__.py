from pathlib import Path

import click
from flask import current_app
from sqlalchemy import create_engine, text


def init_app(app):
    app.extensions["database"] = create_engine(
        app.config["DATABASE_URL"], pool_pre_ping=True, isolation_level="READ COMMITTED",
        connect_args={"init_command": "SET time_zone = '-06:00'"}
    )

    from .respaldo import registrar_comandos

    registrar_comandos(app)

    @app.cli.command("migrar")
    def migrate():
        migrations = sorted(Path(__file__).parent.glob("[0-9][0-9][0-9]_*.sql"))
        with transaction() as db:
            for migration in migrations:
                for statement in migration.read_text().split(";"):
                    if statement.strip():
                        run(db, statement)
            if not one(db, """SELECT 1 FROM information_schema.columns
                WHERE table_schema=DATABASE() AND table_name='productos' AND column_name='imagen'"""):
                run(db, "ALTER TABLE productos ADD COLUMN imagen MEDIUMBLOB")
            estado_tanda = one(db, """SELECT column_type AS tipo FROM information_schema.columns
                WHERE table_schema=DATABASE() AND table_name='tandas' AND column_name='estado'""")
            if "'Interrumpida'" not in estado_tanda["tipo"]:
                run(db, """ALTER TABLE tandas MODIFY estado
                    ENUM('Programada','En proceso','Completada','Interrumpida') NOT NULL DEFAULT 'Programada'""")
            for role in ("Administrador", "Panadero", "Vendedor"):
                run(db, "INSERT IGNORE INTO roles VALUES (:role)", role=role)
        click.echo("Esquema inicial aplicado.")


def transaction():
    return current_app.extensions["database"].begin()


def run(db, sql, **values):
    return db.execute(text(sql), values)


def rows(db, sql, **values):
    return [dict(row) for row in run(db, sql, **values).mappings()]


def one(db, sql, **values):
    row = run(db, sql, **values).mappings().first()
    return dict(row) if row else None
