from flask import Blueprint

bp = Blueprint("ingredientes", __name__, url_prefix="/api/ingredientes")

from . import routes  # noqa: E402, F401
