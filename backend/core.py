import hashlib
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from zoneinfo import ZoneInfo

from flask import g, request, abort

from database import one, transaction

LOCAL = ZoneInfo("America/Mexico_City")
ADMIN = "Administrador"
BAKER = "Panadero"
SELLER = "Vendedor"


def today():
    return datetime.now(LOCAL).date()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def identity():
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme != "Bearer" or len(token) != 43:
        abort(401, "Inicia sesión para continuar.")
    with transaction() as db:
        user = one(db, """SELECT u.id, u.nombre, u.correo, u.rol FROM sesiones s
            JOIN usuarios u ON u.id=s.usuario_id WHERE s.token=:token AND u.activo=1
            AND s.expira>UTC_TIMESTAMP()""", token=digest(token))
    if not user:
        abort(401, "La sesión terminó. Vuelve a iniciar sesión.")
    return user


def allow(*roles):
    def decorator(function):
        @wraps(function)
        def checked(*args, **kwargs):
            g.user = identity()
            if roles and g.user["rol"] not in roles:
                abort(403, "Tu rol no tiene permiso para esta operación.")
            return function(*args, **kwargs)
        return checked
    return decorator


def body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        abort(400, "Envía un objeto JSON.")
    return value


def label(data, field, limit=120):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        abort(400, f"Revisa el campo {field}.")
    return value.strip()


def email(data):
    value = label(data, "correo", 160).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        abort(400, "Escribe un correo válido.")
    return value


def choice(data, field, choices):
    value = data.get(field)
    if value not in choices:
        abort(400, f"Selecciona un valor válido para {field}.")
    return value


def number(data, field, minimum=0, maximum=999999, places=2):
    try:
        value = Decimal(str(data.get(field)))
        if not value.is_finite() or not minimum <= value <= maximum or value != round(value, places):
            raise ValueError
        return value
    except (InvalidOperation, ValueError):
        abort(400, f"Revisa el valor de {field}.")


def integer(data, field, minimum=1, maximum=1_000_000_000):
    return int(number(data, field, minimum, maximum, places=0))


def day(data, field):
    try:
        value = date.fromisoformat(label(data, field, 10))
    except ValueError:
        abort(400, f"Revisa la fecha de {field}.")
    if value < today():
        abort(400, f"La fecha de {field} debe ser vigente.")
    return value


def require(row, message="El registro no existe."):
    if row is None:
        abort(404, message)
    return row


def lines(data, name, id_field, parse):
    values = data.get(name)
    if not isinstance(values, list) or not 1 <= len(values) <= 50 or any(not isinstance(v, dict) for v in values):
        abort(400, "Agrega entre 1 y 50 partidas.")
    output = {}
    for value in values:
        key = integer(value, id_field)
        if key in output:
            abort(400, "Cada partida debe usar un artículo distinto.")
        output[key] = parse(value)
    return dict(sorted(output.items()))
