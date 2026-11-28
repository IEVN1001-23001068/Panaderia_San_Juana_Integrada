from flask import Blueprint

bp = Blueprint("pedidos", __name__, url_prefix="/api/pedidos")

from . import routes, correcciones  # noqa: E402, F401
