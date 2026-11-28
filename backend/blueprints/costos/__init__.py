from flask import Blueprint

bp = Blueprint("costos", __name__, url_prefix="/api/costos")

from . import routes  # noqa: E402, F401
