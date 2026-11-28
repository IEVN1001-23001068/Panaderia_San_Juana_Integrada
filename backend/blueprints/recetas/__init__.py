from flask import Blueprint

bp = Blueprint("recetas", __name__, url_prefix="/api/recetas")

from . import routes  # noqa: E402, F401
