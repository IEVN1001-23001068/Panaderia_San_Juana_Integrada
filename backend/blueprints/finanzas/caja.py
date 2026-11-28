from decimal import Decimal
from uuid import UUID

from flask import abort, g

from core import ADMIN, SELLER, allow, body, choice, integer, label, number, require
from database import one, rows, run, transaction

from . import bp


def caja_activa(db):
    return one(db, "SELECT turno_id FROM caja_activa WHERE id=1 FOR UPDATE")["turno_id"]


def registrar_movimiento(db, pedido, usuario, metodo, concepto, importe):
    turno = caja_activa(db)
    if not turno:
        if usuario is not None and metodo in ("Efectivo", "Tarjeta", "Transferencia"):
            abort(409, "Abre un turno de caja antes de registrar este movimiento.")
        return
    run(db, """INSERT INTO movimientos_caja (turno_id,pedido_id,usuario_id,metodo,concepto,importe)
        VALUES (:turno,:pedido,:usuario,:metodo,:concepto,:importe)""",
        turno=turno, pedido=pedido, usuario=usuario, metodo=metodo, concepto=concepto, importe=importe)


def arqueo(db, turno):
    datos = require(one(db, "SELECT * FROM turnos_caja WHERE id=:id", id=turno))
    datos["movimientos"] = rows(db, """SELECT m.*,p.folio FROM movimientos_caja m
        LEFT JOIN pedidos p ON p.id=m.pedido_id WHERE turno_id=:id ORDER BY m.id""", id=turno)
    por_metodo = {}
    for mov in datos["movimientos"]:
        por_metodo[mov["metodo"]] = por_metodo.get(mov["metodo"], 0) + mov["importe"]
    datos["metodos"] = por_metodo
    datos["efectivo_esperado"] = datos["inicial"] + por_metodo.get("Efectivo", 0)
    return datos


@bp.get("/caja")
@allow(ADMIN, SELLER)
def consultar_caja():
    with transaction() as db:
        turno = caja_activa(db)
        ultimos = rows(db, """SELECT id,apertura,cierre FROM turnos_caja WHERE cierre IS NOT NULL
            ORDER BY id DESC LIMIT 20""")
        return {"activo": arqueo(db, turno) if turno else None, "historial": ultimos}


@bp.get("/caja/<int:id>")
@allow(ADMIN, SELLER)
def detalle_caja(id):
    with transaction() as db:
        caja_activa(db)
        return arqueo(db, id)


@bp.post("/caja/abrir")
@allow(ADMIN, SELLER)
def abrir():
    inicial = number(body(), "inicial")
    with transaction() as db:
        if caja_activa(db):
            abort(409, "Ya hay un turno abierto.")
        turno = run(db, "INSERT INTO turnos_caja (inicial,abre_id) VALUES (:inicial,:usuario)",
                    inicial=inicial, usuario=g.user["id"]).lastrowid
        run(db, "UPDATE caja_activa SET turno_id=:turno WHERE id=1", turno=turno)
        return arqueo(db, turno), 201


@bp.post("/caja/<int:id>/movimientos")
@allow(ADMIN, SELLER)
def ajuste(id):
    data = body()
    tipo = choice(data, "tipo", ("Entrada de efectivo", "Retiro de efectivo"))
    importe = number(data, "importe", minimum=Decimal(".01"))
    motivo = label(data, "motivo", 160)
    try:
        referencia = str(UUID(label(data, "referencia", 36)))
    except ValueError:
        abort(400, "Referencia inválida.")
    importe = importe if tipo == "Entrada de efectivo" else -importe
    with transaction() as db:
        turno = caja_activa(db)
        previo = one(db, """SELECT turno_id,concepto,importe,motivo FROM movimientos_caja
            WHERE referencia=:ref""", ref=referencia)
        if previo:
            if tuple(previo.values()) != (id, tipo, importe, motivo):
                abort(409, "La referencia corresponde a otro movimiento.")
            return arqueo(db, id)
        if turno != id:
            abort(409, "El turno ya no está abierto.")
        run(db, """INSERT INTO movimientos_caja
            (turno_id,usuario_id,metodo,concepto,importe,motivo,referencia)
            VALUES (:turno,:usuario,'Efectivo',:tipo,:importe,:motivo,:ref)""",
            turno=id, usuario=g.user["id"], tipo=tipo, importe=importe, motivo=motivo, ref=referencia)
        return arqueo(db, id), 201


@bp.post("/caja/<int:id>/cerrar")
@allow(ADMIN, SELLER)
def cerrar(id):
    data = body()
    efectivo = number(data, "efectivo")
    tarjeta = number(data, "tarjeta", minimum=-999999)
    transferencia = number(data, "transferencia", minimum=-999999)
    ultimo_movimiento = integer(data, "ultimo_movimiento", minimum=0)
    with transaction() as db:
        turno = caja_activa(db)
        datos = arqueo(db, id)
        if datos["cierre"]:
            if (efectivo, tarjeta, transferencia) != (
                datos["efectivo_contado"], datos["tarjeta_confirmada"], datos["transferencia_confirmada"]
            ):
                abort(409, "El turno ya se cerró con otros importes.")
            return datos
        if turno != id:
            abort(409, "El turno ya no está abierto.")
        if ultimo_movimiento != (datos["movimientos"][-1]["id"] if datos["movimientos"] else 0):
            abort(409, "Se registraron nuevos cobros o movimientos. Pulsa Actualizar totales y revísalos antes de cerrar.")
        descuadre = (efectivo != datos["efectivo_esperado"] or tarjeta != datos["metodos"].get("Tarjeta", 0)
                     or transferencia != datos["metodos"].get("Transferencia", 0))
        nota = label(data, "nota", 160) if descuadre or data.get("nota") else None
        run(db, """UPDATE turnos_caja SET cierre=NOW(),cierra_id=:usuario,efectivo_contado=:efectivo,
            tarjeta_confirmada=:tarjeta,transferencia_confirmada=:transferencia,nota=:nota WHERE id=:id""",
            id=id, usuario=g.user["id"], efectivo=efectivo, tarjeta=tarjeta, transferencia=transferencia, nota=nota)
        run(db, "UPDATE caja_activa SET turno_id=NULL WHERE id=1")
        return arqueo(db, id)
