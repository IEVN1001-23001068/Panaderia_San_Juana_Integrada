from flask import abort, g, request

from core import BAKER, allow, body, require, today
from database import one, rows, run, transaction


def registrar_catalogo(bp, parse, query, readers, writers, read=body):
    name = bp.name

    @bp.get("")
    @allow(*readers)
    def listing():
        with transaction() as db:
            data = rows(db, query, hoy=today())
        if name == "ingredientes":
            for item in data:
                item["bajo"] = item["disponible"] < item["minimo"]
                if g.user["rol"] == BAKER:
                    item.pop("costo")
            if request.args.get("filtro") == "bajo":
                data = [item for item in data if item["bajo"]]
        return {"datos": data}

    @bp.post("")
    @allow(*writers)
    def create():
        values = parse(read())
        fields = ",".join(values)
        placeholders = ",".join(f":{field}" for field in values)
        with transaction() as db:
            result = run(db, f"INSERT INTO {name} ({fields}) VALUES ({placeholders})", **values)
            return {"id": result.lastrowid}, 201

    @bp.put("/<int:id>")
    @allow(*writers)
    def edit(id):
        values = parse(read())
        updates = ",".join(f"{field}=:{field}" for field in values)
        with transaction() as db:
            previous = require(one(db, f"SELECT * FROM {name} WHERE id=:id FOR UPDATE", id=id))
            if name == "ingredientes" and previous["unidad"] != values["unidad"]:
                if one(db, """SELECT id FROM lotes_ingrediente WHERE ingrediente_id=:id
                    UNION SELECT receta_id FROM receta_ingredientes WHERE ingrediente_id=:id
                    UNION SELECT id FROM compra_detalles WHERE ingrediente_id=:id LIMIT 1""", id=id):
                    abort(409, "La unidad está en uso. Registra un ingrediente nuevo para cambiarla.")
            run(db, f"UPDATE {name} SET {updates} WHERE id=:id", id=id, **values)
        return {"id": id}
