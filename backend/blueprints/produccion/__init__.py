from flask import Blueprint

bp = Blueprint("produccion", __name__, url_prefix="/api/produccion")

from . import routes  # noqa: E402, F401
