from flask import Blueprint

bp = Blueprint("inventario_pan", __name__, url_prefix="/api/inventario-pan")

from . import routes  # noqa: E402, F401
