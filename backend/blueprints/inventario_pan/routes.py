from uuid import UUID

from flask import abort, g, request

from core import ADMIN, BAKER, SELLER, allow, body, integer, label, require
from database import one, rows, run, transaction
from database.queries import PRODUCT_STOCK

from . import bp


@bp.get("")
@allow(ADMIN, BAKER, SELLER)
def existencias():
    with transaction() as db:
        return {"datos": rows(db, f"""SELECT p.id,p.nombre,p.existencias,
            {PRODUCT_STOCK} disponible
            FROM productos p ORDER BY p.nombre""")}


@bp.post("/<int:id>/entradas")
@allow(ADMIN)
def agregar_entrada(id):
    data = body()
    piezas = integer(data, "piezas")
    try:
        referencia = UUID(label(data, "referencia", 36))
    except ValueError:
        abort(400, description="Referencia de entrada inválida.")
    evento = f"tienda:{referencia}"
    with transaction() as db:
        require(one(db, "SELECT id FROM productos WHERE id=:id FOR UPDATE", id=id))
        previo = one(db, """SELECT producto_id,piezas FROM movimientos_producto
            WHERE evento=:evento""", evento=evento)
        if previo:
            if (previo["producto_id"], previo["piezas"]) != (id, piezas):
                abort(409, description="La referencia ya se usó en otra entrada.")
            return {"piezas": piezas}
        run(db, """INSERT INTO movimientos_producto (producto_id,piezas,evento)
            VALUES (:id,:piezas,:evento)""", id=id, piezas=piezas, evento=evento)
        run(db, "UPDATE productos SET existencias=existencias+:piezas WHERE id=:id",
            id=id, piezas=piezas)
    return {"piezas": piezas}, 201


@bp.get("/movimientos")
@allow(ADMIN, BAKER, SELLER)
def movimientos():
    producto = request.args.get("producto")
    if producto is not None:
        producto = integer({"producto": producto}, "producto")
    with transaction() as db:
        data = rows(db, """SELECT m.id,p.nombre,m.piezas,m.creado,m.evento,a.motivo,u.nombre usuario
            FROM movimientos_producto m JOIN productos p ON p.id=m.producto_id
            LEFT JOIN ajustes_pan a ON a.movimiento_id=m.id
            LEFT JOIN usuarios u ON u.id=a.usuario_id
            WHERE (:producto IS NULL OR m.producto_id=:producto)
            ORDER BY m.id DESC LIMIT 100""", producto=producto)
    for movimiento in data:
        origen, referencia, *_ = movimiento.pop("evento").split(":")
        origenes = {"tanda": f"Producción · tanda #{referencia}",
                    "pedido": f"Salida · pedido interno #{referencia}",
                    "demo": "Inventario de demostración", "tienda": "Entrada manual de tienda", "ajuste": "Ajuste de conteo físico", "devolucion": "Reintegro por devolución"}
        movimiento["origen"] = origenes.get(origen, "Movimiento de inventario")
    return {"datos": data}


@bp.post("/<int:id>/ajuste")
@allow(ADMIN)
def ajuste(id):
    data = body()
    anterior = integer(data, "anterior", minimum=0)
    nueva = integer(data, "existencia", minimum=0)
    motivo = label(data, "motivo", 160)
    try:
        ref = str(UUID(label(data, "referencia", 36)))
    except ValueError:
        abort(400, "Referencia inválida.")
    evento = f"ajuste:{ref}"
    with transaction() as db:
        product = require(one(db, "SELECT existencias FROM productos WHERE id=:id FOR UPDATE", id=id))
        previo = one(db, """SELECT m.producto_id,a.existencia_anterior,a.existencia_nueva,a.motivo
            FROM movimientos_producto m JOIN ajustes_pan a ON a.movimiento_id=m.id WHERE m.evento=:evento""",
            evento=evento)
        if previo:
            if tuple(previo.values()) != (id, anterior, nueva, motivo):
                abort(409, "La referencia ya se usó en otro ajuste.")
            return {"existencia": nueva}
        if anterior != product["existencias"]:
            abort(409, "El conteo cambió. Actualiza las existencias antes del ajuste.")
        reservas = one(db, """SELECT COALESCE(SUM(piezas),0) cantidad FROM reservas_producto
            WHERE producto_id=:id""", id=id)["cantidad"]
        if nueva < reservas:
            abort(409, f"Hay {reservas} piezas reservadas. Resuelve los pedidos afectados primero.")
        if nueva == anterior:
            abort(400, "El conteo físico coincide con las existencias registradas.")
        movimiento = run(db, """INSERT INTO movimientos_producto (producto_id,piezas,evento)
            VALUES (:id,:delta,:evento)""", id=id, delta=nueva-anterior, evento=evento).lastrowid
        run(db, "UPDATE productos SET existencias=:nueva WHERE id=:id", id=id, nueva=nueva)
        run(db, """INSERT INTO ajustes_pan VALUES (:mov,:usuario,:motivo,:anterior,:nueva)""",
            mov=movimiento, usuario=g.user["id"], motivo=motivo, anterior=anterior, nueva=nueva)
    return {"existencia": nueva}, 201
