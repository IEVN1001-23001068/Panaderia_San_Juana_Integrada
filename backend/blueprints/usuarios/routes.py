from secrets import token_urlsafe

from flask import abort, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from core import ADMIN, BAKER, SELLER, allow, body, choice, digest, email, label, require
from database import one, rows, run, transaction

from . import bp


ROLES = (ADMIN, BAKER, SELLER)
PLACEHOLDER_HASH = generate_password_hash(token_urlsafe())


def validar_clave(data):
    value = data.get("clave")
    if not isinstance(value, str) or not 12 <= len(value) <= 128 or value != value.strip():
        abort(400, "La contraseña debe tener entre 12 y 128 caracteres sin espacios en los extremos.")
    return generate_password_hash(value)


@bp.post("/sesion")
def iniciar_sesion():
    data = body()
    correo = email(data)
    clave = label(data, "clave", 128)
    with transaction() as db:
        user = one(db, "SELECT * FROM usuarios WHERE correo=:correo AND activo=1", correo=correo)
        verified = check_password_hash(user["clave"] if user else PLACEHOLDER_HASH, clave)
        if not user or not verified:
            abort(401, "Correo o contraseña incorrectos.")
        token = token_urlsafe(32)
        run(db, "DELETE FROM sesiones WHERE expira<=UTC_TIMESTAMP()")
        run(db, "INSERT INTO sesiones VALUES (:token,:id,UTC_TIMESTAMP()+INTERVAL 8 HOUR)",
            token=digest(token), id=user["id"])
    return {"token": token, "usuario": {key: user[key] for key in ("id", "nombre", "correo", "rol")}}


@bp.get("/sesion")
@allow()
def datos_sesion():
    return g.user


@bp.post("/sesion/cerrar")
@allow()
def cerrar_sesion():
    with transaction() as db:
        run(db, "DELETE FROM sesiones WHERE token=:token",
            token=digest(request.headers["Authorization"].split(" ", 1)[1]))
    return {"ok": True}


@bp.get("/usuarios")
@allow(ADMIN)
def listar_usuarios():
    with transaction() as db:
        return {"datos": rows(db, "SELECT id,nombre,correo,rol,activo FROM usuarios ORDER BY id")}


@bp.post("/usuarios")
@allow(ADMIN)
def crear_usuario():
    data = body()
    with transaction() as db:
        result = run(db, "INSERT INTO usuarios (nombre,correo,rol,clave) VALUES (:nombre,:correo,:rol,:clave)",
                     nombre=label(data, "nombre"), correo=email(data), rol=choice(data, "rol", ROLES),
                     clave=validar_clave(data))
        return {"id": result.lastrowid}, 201


@bp.post("/usuarios/<int:id>/estado")
@allow(ADMIN)
def estado_usuario(id):
    active = body().get("activo")
    if type(active) is not bool or id == g.user["id"]:
        abort(400, "Selecciona otra cuenta y un estado válido.")
    with transaction() as db:
        require(one(db, "SELECT id FROM usuarios WHERE id=:id FOR UPDATE", id=id))
        run(db, "UPDATE usuarios SET activo=:active WHERE id=:id", active=active, id=id)
        if not active:
            run(db, "DELETE FROM sesiones WHERE usuario_id=:id", id=id)
    return {"ok": True}
