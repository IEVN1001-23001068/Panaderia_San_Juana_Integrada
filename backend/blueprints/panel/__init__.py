from flask import Blueprint

bp = Blueprint("panel", __name__, url_prefix="/api/panel")

from . import routes  # noqa: E402, F401
