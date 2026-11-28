import json
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from flask import abort, g

from core import ADMIN, SELLER, allow, body, choice, digest, integer, label, lines, number, require
from database import one, rows, run, transaction

from ..finanzas.caja import registrar_movimiento
from . import bp
from .routes import event, bloquear_productos


METODOS = ("Efectivo", "Tarjeta", "Transferencia")


def cobros(db, id):
    return rows(db, """SELECT concepto,metodo,SUM(importe) importe FROM (
        SELECT 'Pago' concepto,metodo,importe FROM pagos WHERE pedido_id=:id
        UNION ALL SELECT 'Anticipo',metodo,importe FROM anticipos WHERE pedido_id=:id
        UNION ALL SELECT i.concepto,i.metodo,i.importe FROM importes_correccion_venta i
            JOIN correcciones_venta c ON c.id=i.correccion_id WHERE c.pedido_id=:id
        ) movimientos GROUP BY concepto,metodo HAVING SUM(importe)>0 ORDER BY concepto DESC,metodo""", id=id)


def partidas(db, id):
    return rows(db, """SELECT d.producto_id,d.nombre,d.precio,d.piezas-COALESCE(r.devueltas,0) disponibles
        FROM pedido_detalles d LEFT JOIN (
            SELECT p.producto_id,SUM(p.piezas) devueltas FROM partidas_correccion_venta p
            JOIN correcciones_venta c ON c.id=p.correccion_id WHERE c.pedido_id=:id GROUP BY p.producto_id
        ) r ON r.producto_id=d.producto_id WHERE d.pedido_id=:id ORDER BY d.producto_id""", id=id)


@bp.get("/<int:id>/correcciones")
@allow(ADMIN, SELLER)
def ver_correcciones(id):
    with transaction() as db:
        require(one(db, "SELECT id FROM pedidos WHERE id=:id", id=id))
        historial = rows(db, """SELECT c.id,c.tipo,c.motivo,c.creado,u.nombre usuario,
            COALESCE((SELECT SUM(i.importe) FROM importes_correccion_venta i WHERE i.correccion_id=c.id),0) neto
            FROM correcciones_venta c JOIN usuarios u ON u.id=c.usuario_id WHERE c.pedido_id=:id
            ORDER BY c.id DESC""", id=id)
        for fila in historial:
            fila["importes"] = rows(db, """SELECT concepto,metodo,importe FROM importes_correccion_venta
                WHERE correccion_id=:id ORDER BY concepto,importe""", id=fila["id"])
            fila["partidas"] = rows(db, """SELECT d.nombre,p.piezas,p.reintegradas FROM partidas_correccion_venta p
                JOIN pedido_detalles d ON d.producto_id=p.producto_id AND d.pedido_id=:pedido
                WHERE p.correccion_id=:id ORDER BY d.nombre""", pedido=id, id=fila["id"])
        return {"historial": historial, "partidas": partidas(db, id), "cobros": cobros(db, id)}


@bp.post("/<int:id>/correcciones")
@allow(ADMIN)
def corregir(id):
    data = body()
    tipo = choice(data, "tipo", ("Anulación", "Devolución", "Método de pago"))
    motivo = label(data, "motivo", 160)
    try:
        referencia = str(UUID(label(data, "referencia", 36)))
    except ValueError:
        abort(400, "Referencia inválida.")
    amounts = []
    items = {}
    with transaction() as db:
        order = require(one(db, "SELECT estado,total FROM pedidos WHERE id=:id FOR UPDATE", id=id))
        huella = digest(json.dumps(data, sort_keys=True))
        previa = one(db, "SELECT pedido_id,huella FROM correcciones_venta WHERE referencia=:ref", ref=referencia)
        if previa:
            if (previa["pedido_id"], previa["huella"]) != (id, huella):
                abort(409, "La referencia corresponde a otra corrección.")
            return {"ok": True}
        if order["estado"] != "Entregado":
            abort(409, "Esta corrección requiere una venta ya entregada.")
        disponibles = cobros(db, id)
        costo_recuperado = Decimal(0)
        if tipo == "Método de pago":
            concepto = choice(data, "concepto", ("Pago", "Anticipo"))
            metodo = choice(data, "metodo", METODOS)
            nuevo = choice(data, "nuevo_metodo", METODOS)
            cobro = next((c for c in disponibles if (c["concepto"], c["metodo"]) == (concepto, metodo)), None)
            if not cobro or metodo == nuevo:
                abort(400, "Selecciona un cobro vigente y un método distinto.")
            importe = number(data, "importe", minimum=Decimal(".01"), maximum=Decimal("9999999999.99"))
            if importe != cobro["importe"]:
                abort(409, "El importe vigente cambió. Vuelve a abrir el pedido para revisarlo.")
            amounts = [(concepto, metodo, -importe), (concepto, nuevo, importe)]
        else:
            def parse(item):
                piezas = integer(item, "piezas")
                return piezas, integer(item, "reintegradas", minimum=0, maximum=piezas)
            items = lines(data, "partidas", "producto_id", parse)
            detalle = {d["producto_id"]: d for d in partidas(db, id) if d["disponibles"] > 0}
            if any(pid not in detalle or qty > detalle[pid]["disponibles"] for pid, (qty, _) in items.items()):
                abort(409, "Una partida rebasa las piezas que aún se pueden devolver.")
            completa = items.keys() == detalle.keys() and all(q == detalle[pid]["disponibles"] for pid, (q, _) in items.items())
            if tipo == "Anulación" and not completa:
                abort(400, "Para anular devuelve todas las piezas pendientes.")
            monto = sum(detalle[pid]["precio"] * q for pid, (q, _) in items.items())
            for cobro in disponibles:
                aplicar = min(monto, cobro["importe"])
                if aplicar:
                    amounts.append((cobro["concepto"], cobro["metodo"], -aplicar))
                    monto -= aplicar
                if monto == 0:
                    break
            if monto:
                abort(409, "El importe supera lo cobrado que queda por devolver.")
            bloquear_productos(db, items)
            original = one(db, "SELECT costo_estimado FROM costos_entrega WHERE pedido_id=:id", id=id)
            if original and original["costo_estimado"] is not None:
                valor = sum(detalle[pid]["precio"] * recovered for pid, (_, recovered) in items.items())
                costo_recuperado = (original["costo_estimado"] * valor / order["total"]).quantize(
                    Decimal(".01"), rounding=ROUND_HALF_UP)
            if completa:
                run(db, "UPDATE pedidos SET estado='Cancelado' WHERE id=:id", id=id)
                event(db, id, "Cancelado", g.user["id"])
        ajuste = run(db, """INSERT INTO correcciones_venta (pedido_id,usuario_id,tipo,motivo,referencia,huella,costo_recuperado)
            VALUES (:id,:usuario,:tipo,:motivo,:ref,:huella,:costo)""", id=id, usuario=g.user["id"], tipo=tipo,
            motivo=motivo, ref=referencia, huella=huella, costo=costo_recuperado).lastrowid
        for pid, (qty, recovered) in items.items():
            run(db, "INSERT INTO partidas_correccion_venta VALUES (:id,:pid,:qty,:recovered)",
                id=ajuste, pid=pid, qty=qty, recovered=recovered)
            if recovered:
                run(db, "UPDATE productos SET existencias=existencias+:qty WHERE id=:id", id=pid, qty=recovered)
                run(db, """INSERT INTO movimientos_producto (producto_id,piezas,evento)
                    VALUES (:id,:qty,:evento)""", id=pid, qty=recovered, evento=f"devolucion:{ajuste}:producto:{pid}")
        for concepto, metodo, importe in amounts:
            run(db, "INSERT INTO importes_correccion_venta VALUES (:id,:concepto,:metodo,:importe)",
                id=ajuste, concepto=concepto, metodo=metodo, importe=importe)
            registrar_movimiento(db, id, g.user["id"], metodo,
                "Corrección de pago" if tipo == "Método de pago" else "Devolución", importe)
    return {"ok": True}, 201
