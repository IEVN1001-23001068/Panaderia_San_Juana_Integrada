from flask import Blueprint

bp = Blueprint("productos", __name__, url_prefix="/api/productos")

from . import routes  # noqa: E402, F401
