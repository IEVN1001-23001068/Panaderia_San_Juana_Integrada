import os
from datetime import date, datetime
from pathlib import Path

from flask import Flask, abort, jsonify, send_from_directory
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from sqlalchemy.exc import IntegrityError, OperationalError
from werkzeug.exceptions import HTTPException, default_exceptions

from database import init_app


class JSONLocal(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return DefaultJSONProvider.default(value)


def create_app(settings=None):
    app = Flask(__name__, static_folder=None)
    app.json = JSONLocal(app)
    frontend_output = Path(os.environ["SANJUANA_FRONTEND_DIR"]) if "SANJUANA_FRONTEND_DIR" in os.environ else (
        Path(__file__).resolve().parents[1] / "frontend/dist/frontend"
    )
    app.config.from_mapping(
        DATABASE_URL=os.getenv("DATABASE_URL", "mysql+pymysql://sanjuana@127.0.0.1:3308/san_juana"),
        FRONTEND_DIR=frontend_output / "browser",
        MAX_CONTENT_LENGTH=64 * 1024,
        CORS_ORIGINS=os.getenv("CORS_ORIGINS", "http://localhost:4200").split(","),
    )
    app.config.update(settings or {})
    init_app(app)
    CORS(app, resources={r"/api/.*": {
        "origins": [value.strip() for value in app.config["CORS_ORIGINS"] if value.strip() and value.strip() != "*"],
        "methods": ["GET", "POST", "PUT", "OPTIONS"],
        "allow_headers": ["Authorization", "Content-Type"],
    }})

    from blueprints import registrar_blueprints
    from seed import registrar_semilla

    registrar_blueprints(app)
    registrar_semilla(app)

    @app.get("/api/salud")
    def health():
        from database import run, transaction

        with transaction() as db:
            run(db, "SELECT 1")
        return {"estado": "ok"}

    @app.get("/")
    @app.get("/<path:path>")
    def frontend(path=""):
        if path == "api" or path.startswith("api/"):
            abort(404, "Ruta de API desconocida.")
        directory = Path(app.config["FRONTEND_DIR"])
        if Path(path).suffix:
            return send_from_directory(directory, path)
        return send_from_directory(directory, "index.html")

    @app.errorhandler(HTTPException)
    def error_http(error):
        defaults = {
            400: "La solicitud contiene datos inválidos.",
            401: "Inicia sesión para continuar.",
            403: "No tienes permiso para acceder a esta sección.",
            404: "No encontramos el recurso solicitado.",
            405: "Esta operación no está disponible para la ruta solicitada.",
            413: "La solicitud supera el tamaño máximo permitido.",
            415: "El formato de la solicitud no es compatible.",
            500: "Ocurrió un error interno. Intenta de nuevo.",
        }
        exception_type = default_exceptions.get(error.code)
        description = error.description
        if exception_type and description == exception_type.description:
            description = defaults.get(error.code, "No se pudo completar la solicitud.")
        return jsonify(error=description), error.code

    @app.errorhandler(IntegrityError)
    def error_integridad(error):
        return jsonify(error="El registro está duplicado o contiene una referencia inválida."), 409

    @app.errorhandler(OperationalError)
    def error_base_datos(error):
        app.logger.warning("Falla operativa de base de datos (%s).", type(error).__name__)
        return jsonify(error="La operación no está disponible en este momento. Intenta de nuevo."), 503

    @app.after_request
    def sin_cache(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return app
