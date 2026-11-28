from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from flask import abort, g, request

from core import ADMIN, allow, body, day, integer, label, lines, number, require, today
from database import one, rows, run, transaction

from . import bp


def partida_compra(item):
    caducidad = day(item, "caducidad")
    costo = number(item, "costo")
    if item.get("presentacion") != "Caja":
        return number(item, "cantidad", Decimal(".001"), places=3), caducidad, costo, None
    cajas = integer(item, "cantidad", maximum=10000)
    unidades = number(item, "unidades_por_caja", Decimal(".001"), places=3)
    cantidad = cajas * unidades
    if cantidad > 999999999:
        abort(400, "La cantidad total supera el máximo del inventario.")
    costo_unitario = costo_por_unidad(costo, unidades)
    return cantidad, caducidad, costo_unitario, (cajas, unidades, costo)


def costo_por_unidad(costo, unidades):
    costo_unitario = (costo / unidades).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    if costo_unitario > 9999999999:
        abort(400, "El costo por unidad supera el máximo.")
    return costo_unitario


@bp.get("")
@allow(ADMIN)
def listar_compras():
    with transaction() as db:
        data = rows(db, """SELECT c.id,p.nombre proveedor,c.estado,c.creado,
            SUM(COALESCE(pc.cajas*pc.costo_caja,d.cantidad*d.costo)) importe,COUNT(d.id) partidas,
            SUM(COALESCE(r.recibida,0)) entregado
            FROM compras c JOIN proveedores p ON p.id=c.proveedor_id JOIN compra_detalles d ON d.compra_id=c.id
            LEFT JOIN presentaciones_compra pc ON pc.detalle_id=d.id
            LEFT JOIN (SELECT detalle_id,SUM(cantidad) recibida FROM lotes_recepcion GROUP BY detalle_id) r ON r.detalle_id=d.id
            WHERE (:pending=0 OR c.estado='Pendiente') GROUP BY c.id,p.nombre ORDER BY c.id DESC""",
                    pending=request.args.get("filtro") == "pendientes")
    return {"datos": data}


@bp.post("")
@allow(ADMIN)
def crear_compra():
    data = body()
    supplier = integer(data, "proveedor_id")
    items = lines(data, "partidas", "ingrediente_id", partida_compra)
    with transaction() as db:
        require(one(db, "SELECT id FROM proveedores WHERE id=:id", id=supplier))
        result = run(db, "INSERT INTO compras (proveedor_id) VALUES (:id)", id=supplier)
        for id, (quantity, expiry, cost, caja) in items.items():
            item = require(one(db, "SELECT unidad FROM ingredientes WHERE id=:id FOR UPDATE", id=id))
            if item["unidad"] == "pza" and (quantity != round(quantity) or caja and caja[1] != round(caja[1])):
                abort(400, "Captura una cantidad entera para ingredientes en piezas.")
            detalle = run(db, """INSERT INTO compra_detalles (compra_id,ingrediente_id,cantidad,caducidad,costo)
                VALUES (:purchase,:id,:quantity,:expiry,:cost)""",
                purchase=result.lastrowid, id=id, quantity=quantity, expiry=expiry, cost=cost)
            if caja:
                run(db, "INSERT INTO presentaciones_compra VALUES (:id,:cajas,:unidades,:costo)",
                    id=detalle.lastrowid, cajas=caja[0], unidades=caja[1], costo=caja[2])
    return {"id": result.lastrowid}, 201


def datos_lote(item):
    try:
        caducidad = date.fromisoformat(label(item, "caducidad", 10))
    except ValueError:
        abort(400, "Indica una fecha de caducidad válida.")
    return number(item, "cantidad", Decimal(".001"), places=3), caducidad


def partidas_recepcion(db, id):
    return rows(db, """SELECT d.id,d.ingrediente_id,i.nombre,i.unidad,d.cantidad,d.caducidad,d.costo costo_unitario,
        COALESCE(p.costo_caja,d.costo) costo,p.cajas,p.unidades_por_caja,
        CASE WHEN c.estado='Recibida' THEN d.cantidad ELSE COALESCE(r.recibida,0) END recibida
        FROM compra_detalles d JOIN compras c ON c.id=d.compra_id JOIN ingredientes i ON i.id=d.ingrediente_id
        LEFT JOIN presentaciones_compra p ON p.detalle_id=d.id
        LEFT JOIN (SELECT detalle_id,SUM(cantidad) recibida FROM lotes_recepcion GROUP BY detalle_id) r ON r.detalle_id=d.id
        WHERE d.compra_id=:id ORDER BY d.ingrediente_id""", id=id)


@bp.post("/<int:id>/recibir")
@allow(ADMIN)
def recibir_compra(id):
    data = body()
    parcial = "partidas" in data
    ref = None
    if parcial:
        try:
            ref = str(UUID(label(data, "referencia", 36)))
        except ValueError:
            abort(400, "Referencia inválida.")
        seleccion = lines(data, "partidas", "detalle_id", datos_lote)
    with transaction() as db:
        purchase = require(one(db, "SELECT estado FROM compras WHERE id=:id FOR UPDATE", id=id))
        if ref:
            previa = one(db, "SELECT id,compra_id FROM entregas_compra WHERE referencia=:ref", ref=ref)
            if previa:
                guardada = rows(db, """SELECT r.detalle_id,r.cantidad,l.caducidad,p.unidades_por_caja
                    FROM lotes_recepcion r JOIN lotes_ingrediente l ON l.id=r.lote_id
                    LEFT JOIN presentaciones_compra p ON p.detalle_id=r.detalle_id WHERE r.entrega_id=:id""",
                    id=previa["id"])
                anterior = {r["detalle_id"]: (r["cantidad"] / (r["unidades_por_caja"] or 1), r["caducidad"])
                            for r in guardada}
                if previa["compra_id"] != id or anterior != seleccion:
                    abort(409, "La referencia corresponde a otra recepción.")
                return {"estado": purchase["estado"]}
        if purchase["estado"] == "Recibida":
            if parcial:
                abort(409, "La compra ya se recibió por completo.")
            return {"estado": "Recibida"}
        items = partidas_recepcion(db, id)
        if parcial and not seleccion.keys() <= {item["id"] for item in items}:
            abort(400, "La recepción contiene una partida de otra compra.")
        entrada = run(db, """INSERT INTO entregas_compra (compra_id,usuario_id,referencia)
            VALUES (:id,:usuario,:ref)""", id=id, usuario=g.user["id"], ref=ref).lastrowid
        completa = True
        for item in items:
            pendiente = item["cantidad"] - item["recibida"]
            cantidad, caducidad = (seleccion.get(item["id"], (0, item["caducidad"])) if parcial
                                   else (pendiente, item["caducidad"]))
            if parcial and item["cajas"]:
                if cantidad != round(cantidad):
                    abort(400, "Indica un número entero de cajas.")
                cantidad *= item["unidades_por_caja"]
            if cantidad > pendiente or (item["unidad"] == "pza" and cantidad != round(cantidad)):
                abort(400, f"Revisa la cantidad recibida de {item['nombre']}.")
            completa = completa and cantidad == pendiente
            if not cantidad:
                continue
            if caducidad < today():
                abort(409, "Captura la caducidad vigente del lote recibido.")
            ingrediente = item["ingrediente_id"]
            run(db, "SELECT id FROM ingredientes WHERE id=:id FOR UPDATE", id=ingrediente)
            lote = run(db, """INSERT INTO lotes_ingrediente (ingrediente_id,saldo,caducidad)
                VALUES (:ingrediente,:cantidad,:caducidad)""",
                ingrediente=ingrediente, cantidad=cantidad, caducidad=caducidad).lastrowid
            run(db, "INSERT INTO lotes_recepcion VALUES (:entrada,:detalle,:lote,:cantidad)",
                entrada=entrada, detalle=item["id"], lote=lote, cantidad=cantidad)
            run(db, "INSERT INTO movimientos_ingrediente (lote_id,cantidad,evento) VALUES (:id,:qty,:evento)",
                id=lote, qty=cantidad, evento=f"compra:{item['id']}:recepcion:{entrada}")
            run(db, "UPDATE ingredientes SET costo=:costo WHERE id=:id", costo=item["costo_unitario"], id=ingrediente)
        if completa:
            run(db, "UPDATE compras SET estado='Recibida' WHERE id=:id", id=id)
    return {"estado": "Recibida" if completa else "Pendiente"}


@bp.get("/<int:id>/partidas")
@allow(ADMIN)
def detalles(id):
    with transaction() as db:
        require(one(db, "SELECT id FROM compras WHERE id=:id", id=id))
        partidas = partidas_recepcion(db, id)
        entregas = rows(db, """SELECT e.id,e.creado,u.nombre usuario,r.detalle_id,r.cantidad,l.caducidad
            FROM entregas_compra e JOIN usuarios u ON u.id=e.usuario_id JOIN lotes_recepcion r ON r.entrega_id=e.id
            JOIN lotes_ingrediente l ON l.id=r.lote_id WHERE e.compra_id=:id ORDER BY e.id DESC""", id=id)
        historial = rows(db, """SELECT c.detalle_id,c.costo_anterior,c.costo_nuevo,c.motivo,c.creado,u.nombre usuario
            FROM correcciones_compra c JOIN compra_detalles d ON d.id=c.detalle_id
            JOIN usuarios u ON u.id=c.usuario_id WHERE d.compra_id=:id ORDER BY c.id DESC""", id=id)
    return {"partidas": partidas, "historial": historial, "entregas": entregas}


@bp.put("/<int:id>/partidas/<int:detalle>/costo")
@allow(ADMIN)
def corregir_costo(id, detalle):
    data = body()
    costo = number(data, "costo")
    anterior = number(data, "costo_anterior")
    motivo = label(data, "motivo", 160)
    with transaction() as db:
        require(one(db, "SELECT estado FROM compras WHERE id=:id FOR UPDATE", id=id))
        partida = require(one(db, """SELECT ingrediente_id,costo FROM compra_detalles
            WHERE id=:detalle AND compra_id=:id FOR UPDATE""", detalle=detalle, id=id))
        caja = one(db, "SELECT costo_caja,unidades_por_caja FROM presentaciones_compra WHERE detalle_id=:id",
                   id=detalle)
        vigente = caja["costo_caja"] if caja else partida["costo"]
        if costo == vigente:
            return {"ok": True}
        if anterior != vigente:
            abort(409, "El costo cambió. Vuelve a abrir la compra y revisa el valor vigente.")
        unitario = costo_por_unidad(costo, caja["unidades_por_caja"]) if caja else costo
        ingrediente = partida["ingrediente_id"]
        run(db, "SELECT id FROM ingredientes WHERE id=:id FOR UPDATE", id=ingrediente)
        if caja:
            run(db, "UPDATE presentaciones_compra SET costo_caja=:costo WHERE detalle_id=:id",
                costo=costo, id=detalle)
        run(db, "UPDATE compra_detalles SET costo=:costo WHERE id=:id", costo=unitario, id=detalle)
        ultima = one(db, """SELECT m.evento FROM movimientos_ingrediente m
                JOIN lotes_ingrediente l ON l.id=m.lote_id
                WHERE l.ingrediente_id=:id AND m.evento LIKE 'compra:%' ORDER BY m.id DESC LIMIT 1""",
                         id=ingrediente)
        if ultima and ultima["evento"].split(":")[1] == str(detalle):
            run(db, "UPDATE ingredientes SET costo=:costo WHERE id=:id", costo=unitario, id=ingrediente)
        run(db, """INSERT INTO correcciones_compra (detalle_id,usuario_id,motivo,costo_anterior,costo_nuevo)
            VALUES (:id,:usuario,:motivo,:antes,:despues)""", id=detalle, usuario=g.user["id"],
            motivo=motivo, antes=vigente, despues=costo)
    return {"ok": True}
