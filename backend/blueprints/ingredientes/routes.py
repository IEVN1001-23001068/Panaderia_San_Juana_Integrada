from decimal import Decimal
from uuid import UUID

from flask import abort

from core import ADMIN, BAKER, allow, body, choice, day, label, number, require, today
from database import one, rows, run, transaction
from database.queries import INGREDIENT_STOCK

from ..catalog import registrar_catalogo
from . import bp


def datos_ingrediente(data):
    return dict(nombre=label(data, "nombre"), unidad=choice(data, "unidad", ("kg", "L", "pza")),
                minimo=number(data, "minimo", places=3), costo=number(data, "costo"))


registrar_catalogo(bp, datos_ingrediente, f"""SELECT i.*, {INGREDIENT_STOCK} disponible,
    (SELECT MIN(caducidad) FROM lotes_ingrediente l WHERE l.ingrediente_id=i.id AND l.saldo>0
        AND l.caducidad>=:hoy) caducidad FROM ingredientes i ORDER BY i.nombre""", (ADMIN, BAKER), (ADMIN,))


@bp.get("/<int:id>/movimientos")
@allow(ADMIN, BAKER)
def listar_movimientos(id):
    with transaction() as db:
        data = rows(db, """SELECT m.cantidad,m.evento,m.creado,l.caducidad FROM movimientos_ingrediente m
            JOIN lotes_ingrediente l ON l.id=m.lote_id WHERE l.ingrediente_id=:id
            ORDER BY m.id DESC LIMIT 100""", id=id)
    return {"datos": data}


@bp.post("/<int:id>/entradas")
@allow(ADMIN)
def registrar_entrada(id):
    datos = body()
    cantidad = number(datos, "cantidad", Decimal("0.001"), places=3)
    caducidad = day(datos, "caducidad")
    try:
        referencia = UUID(label(datos, "referencia", 36))
    except ValueError:
        abort(400, "La referencia de la entrada es inválida.")
    evento = f"entrada:{referencia}"

    with transaction() as db:
        ingrediente = require(one(db, "SELECT unidad FROM ingredientes WHERE id=:id FOR UPDATE", id=id))
        if ingrediente["unidad"] == "pza" and cantidad != round(cantidad):
            abort(400, "La cantidad debe ser un número entero de piezas.")

        anterior = one(db, """SELECT l.id,l.ingrediente_id,l.caducidad,m.cantidad
            FROM movimientos_ingrediente m JOIN lotes_ingrediente l ON l.id=m.lote_id
            WHERE m.evento=:evento""", evento=evento)
        if anterior:
            if (anterior["ingrediente_id"], anterior["caducidad"], anterior["cantidad"]) != (id, caducidad, cantidad):
                abort(409, "La referencia ya se utilizó para otra entrada.")
            return {"lote": anterior["id"]}

        lote = run(db, """INSERT INTO lotes_ingrediente (ingrediente_id,saldo,caducidad)
            VALUES (:id,:cantidad,:caducidad)""", id=id, cantidad=cantidad, caducidad=caducidad).lastrowid
        run(db, """INSERT INTO movimientos_ingrediente (lote_id,cantidad,evento)
            VALUES (:lote,:cantidad,:evento)""", lote=lote, cantidad=cantidad, evento=evento)
        return {"lote": lote}, 201


@bp.post("/<int:id>/ajuste")
@allow(ADMIN)
def ajustar_existencia(id):
    datos = body()
    objetivo = number(datos, "existencia", maximum=999999999, places=3)
    esperado = number(datos, "existencia_anterior", maximum=999999999, places=3)
    with transaction() as db:
        ingrediente = require(one(db, "SELECT unidad FROM ingredientes WHERE id=:id FOR UPDATE", id=id))
        if ingrediente["unidad"] == "pza" and objetivo != round(objetivo):
            abort(400, "La existencia debe ser un número entero de piezas.")
        hoy = today()
        lotes = rows(db, """SELECT id,saldo FROM lotes_ingrediente WHERE ingrediente_id=:id
            AND caducidad>=:hoy AND saldo>0 ORDER BY caducidad,id FOR UPDATE""", id=id, hoy=hoy)
        actual = sum((lote["saldo"] for lote in lotes), Decimal(0))
        if actual == objetivo:
            return {"existencia": actual}
        if actual != esperado:
            abort(409, "La existencia cambió. Actualiza la lista y vuelve a abrir el ajuste.")
        try:
            ajuste = UUID(label(datos, "referencia", 36))
        except ValueError:
            abort(400, "La referencia del ajuste es inválida.")
        diferencia = objetivo - actual
        if diferencia > 0:
            caducidad = day(datos, "caducidad")
            lote = run(db, """INSERT INTO lotes_ingrediente (ingrediente_id,saldo,caducidad)
                VALUES (:id,:saldo,:caducidad)""", id=id, saldo=diferencia, caducidad=caducidad).lastrowid
            run(db, """INSERT INTO movimientos_ingrediente (lote_id,cantidad,evento)
                VALUES (:lote,:cantidad,:evento)""", lote=lote, cantidad=diferencia, evento=f"ajuste:{ajuste}:{lote}")
        else:
            pendiente = -diferencia
            for lote in lotes:
                retiro = min(pendiente, lote["saldo"])
                run(db, "UPDATE lotes_ingrediente SET saldo=saldo-:retiro WHERE id=:id",
                    retiro=retiro, id=lote["id"])
                run(db, """INSERT INTO movimientos_ingrediente (lote_id,cantidad,evento)
                    VALUES (:lote,:cantidad,:evento)""", lote=lote["id"], cantidad=-retiro,
                    evento=f"ajuste:{ajuste}:{lote['id']}")
                pendiente -= retiro
                if not pendiente:
                    break
    return {"existencia": objetivo}
