from decimal import Decimal

from flask import abort, g

from core import ADMIN, BAKER, allow, body, integer, lines, number, require
from database import one, rows, run, transaction
from database.queries import RECIPES, ingredientes_receta

from . import bp
from ..productos.routes import datos_producto


QUANTITY = Decimal(".001")


@bp.get("")
@allow(ADMIN, BAKER)
def listar_recetas():
    with transaction() as db:
        data = rows(db, RECIPES + " ORDER BY p.id")
        for recipe in data:
            recipe["ingredientes"] = ingredientes_receta(db, recipe["id"])
            if g.user["rol"] == BAKER:
                for field in ("precio", "indirectos"):
                    recipe.pop(field)
                for item in recipe["ingredientes"]:
                    item.pop("costo")
    return {"datos": data}


@bp.post("")
@allow(ADMIN)
def guardar_receta():
    data = body()
    nuevo = data.get("producto_nuevo")
    product_id = integer(data, "producto_id") if nuevo is None else None
    if nuevo is not None and not isinstance(nuevo, dict):
        abort(400, "Indica los datos del pan nuevo.")
    base_id = integer(data, "receta_base_id") if data.get("receta_base_id") is not None else None
    if base_id is not None and nuevo is not None:
        abort(400, "Selecciona una receta vigente para editar.")
    yield_ = integer(data, "rendimiento", maximum=1000)
    indirect = number(data, "indirectos")
    ingredients = lines(data, "ingredientes", "ingrediente_id",
                        lambda item: number(item, "cantidad", QUANTITY, places=3))
    with transaction() as db:
        if nuevo is not None:
            valores = datos_producto(nuevo | {"activo": True})
            product_id = run(db, """INSERT INTO productos (nombre,descripcion,precio,activo)
                VALUES (:nombre,:descripcion,:precio,:activo)""", **valores).lastrowid
        product_row = require(one(db, "SELECT nombre FROM productos WHERE id=:id FOR UPDATE", id=product_id))
        previous = one(db, """SELECT id,version FROM recetas
            WHERE producto_id=:id ORDER BY version DESC LIMIT 1""", id=product_id)
        if base_id is not None and (not previous or previous["id"] != base_id):
            abort(409, "La receta cambió. Vuelve a abrir la versión vigente para editarla.")
        version = previous["version"] + 1 if previous else 1
        names = []
        for ingredient_id, quantity in ingredients.items():
            item = require(one(db, "SELECT nombre,unidad FROM ingredientes WHERE id=:id FOR UPDATE",
                               id=ingredient_id))
            if item["unidad"] == "pza" and quantity != round(quantity):
                abort(400, "Un ingrediente en piezas debe registrarse en cantidades enteras.")
            names.append(item["nombre"].lower())
        if product_row["nombre"].lower() == "bolillo" and "agua" not in names:
            abort(400, "La receta de bolillo debe incluir agua.")
        result = run(db, """INSERT INTO recetas (producto_id,version,rendimiento,indirectos)
            VALUES (:producto,:version,:yield_,:indirect)""",
                     producto=product_id, version=version, yield_=yield_, indirect=indirect)
        for id, quantity in ingredients.items():
            run(db, "INSERT INTO receta_ingredientes VALUES (:receta,:id,:quantity)",
                receta=result.lastrowid, id=id, quantity=quantity)
    return {"id": result.lastrowid, "version": version}, 201


@bp.post("/<int:id>/simular")
@allow(ADMIN, BAKER)
def simular_receta(id):
    pieces = integer(body(), "piezas", maximum=100_000)
    with transaction() as db:
        recipe = require(one(db, "SELECT rendimiento FROM recetas WHERE id=:id", id=id))
        items = ingredientes_receta(db, id)
    count = (pieces + recipe["rendimiento"] - 1) // recipe["rendimiento"]
    for item in items:
        item["cantidad"] *= count
        item.pop("costo")
    return {"tandas": count, "sobrantes": count * recipe["rendimiento"] - pieces, "ingredientes": items}
