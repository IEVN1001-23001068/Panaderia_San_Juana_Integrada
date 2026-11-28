from decimal import Decimal
from io import BytesIO

from flask import Response, abort, request
from PIL import Image, ImageOps

from core import ADMIN, BAKER, SELLER, body, choice, label, number, require
from database import one, rows, transaction
from database.queries import PRODUCT_STOCK

from ..catalog import registrar_catalogo
from . import bp


MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")


def leer_producto():
    if request.mimetype != "multipart/form-data":
        return body()
    request.max_content_length = MAX_IMAGE_BYTES + 64 * 1024
    data = request.form.to_dict()
    data["activo"] = {"true": True, "false": False}.get(data.get("activo"))
    return data


def datos_producto(data):
    values = dict(nombre=label(data, "nombre"), descripcion=label(data, "descripcion", 255),
                  precio=number(data, "precio", Decimal(".01")), activo=choice(data, "activo", (True, False)))
    if request.mimetype == "multipart/form-data" and "imagen" in request.files:
        upload = request.files["imagen"]
        content = upload.read(MAX_IMAGE_BYTES + 1)
        if len(content) > MAX_IMAGE_BYTES:
            abort(413, "La imagen debe pesar como máximo 5 MB.")
        try:
            with Image.open(BytesIO(content), formats=IMAGE_FORMATS) as source:
                if source.width * source.height > 24_000_000:
                    abort(400, "La imagen supera los 24 megapíxeles.")
                image = ImageOps.exif_transpose(source)
                image.thumbnail((1024, 1024))
                output = BytesIO()
                image.convert("RGBA").save(output, "WEBP", quality=86)
        except (OSError, ValueError, Image.DecompressionBombError):
            abort(400, "Selecciona una imagen JPG, PNG o WebP válida.")
        values["imagen"] = output.getvalue()
    return values


registrar_catalogo(bp, datos_producto, f"""SELECT p.id,p.nombre,p.descripcion,p.precio,p.existencias,p.activo,
    {PRODUCT_STOCK} disponible, p.imagen IS NOT NULL tiene_imagen FROM productos p
    ORDER BY p.id""", (ADMIN, BAKER, SELLER), (ADMIN,), read=leer_producto)


@bp.get("/<int:id>/imagen")
def imagen_producto(id):
    with transaction() as db:
        product = require(one(db, "SELECT imagen FROM productos WHERE id=:id AND imagen IS NOT NULL", id=id))
    return Response(product["imagen"], mimetype="image/webp")


@bp.get("/publico")
def catalogo_publico():
    with transaction() as db:
        data = rows(db, f"""SELECT p.id,p.nombre,p.descripcion,p.precio,{PRODUCT_STOCK} disponible,
            p.imagen IS NOT NULL tiene_imagen,
            (SELECT rendimiento FROM recetas WHERE producto_id=p.id ORDER BY version DESC LIMIT 1) rendimiento
            FROM productos p WHERE activo=1 ORDER BY p.id""")
    return {"datos": data}
