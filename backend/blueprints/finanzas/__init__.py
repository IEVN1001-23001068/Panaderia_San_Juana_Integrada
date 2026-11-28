from flask import Blueprint

bp = Blueprint("finanzas", __name__, url_prefix="/api/finanzas")

from . import caja, routes  # noqa: E402, F401
