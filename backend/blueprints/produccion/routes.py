from flask import abort, g, request

from core import ADMIN, BAKER, SELLER, allow, body, day, integer, label, lines, number, require, today
from database import one, rows, run, transaction
from database.queries import COLA_PRODUCCION

from . import bp


@bp.get("")
@allow(ADMIN, BAKER, SELLER)
def listar_tandas():
    with transaction() as db:
        data = rows(db, """SELECT t.id,p.nombre producto,r.version,t.cantidad,t.programada,t.estado,
            t.cantidad*r.rendimiento esperadas,t.aceptadas,t.merma,
            CASE WHEN t.estado='Completada' THEN t.aceptadas+t.merma-t.cantidad*r.rendimiento END extras,u.nombre responsable,it.motivo interrupcion
            FROM tandas t JOIN recetas r ON r.id=t.receta_id JOIN productos p ON p.id=r.producto_id
            JOIN usuarios u ON u.id=t.responsable LEFT JOIN interrupciones_tanda it ON it.tanda_id=t.id
            WHERE (:pending=0 OR t.estado IN ('Programada','En proceso')) ORDER BY t.programada DESC,t.id DESC""",
                    pending=request.args.get("filtro") == "pendientes")
    return {"datos": data}


@bp.post("")
@allow(ADMIN, BAKER)
def programar_tanda():
    data = body()
    recipe = integer(data, "receta_id")
    count = integer(data, "cantidad", maximum=100)
    planned = day(data, "programada")
    with transaction() as db:
        require(one(db, "SELECT id FROM recetas WHERE id=:id", id=recipe))
        result = run(db, """INSERT INTO tandas (receta_id,cantidad,programada,responsable)
            VALUES (:recipe,:count,:planned,:responsible)""",
                     recipe=recipe, count=count, planned=planned, responsible=g.user["id"])
    return {"id": result.lastrowid}, 201


@bp.get("/cola")
@allow(ADMIN, BAKER)
def cola():
    with transaction() as db:
        return {"datos": rows(db, COLA_PRODUCCION + " ORDER BY retiro,pedido,producto", hoy=today())}


@bp.post("/<int:id>/iniciar")
@allow(ADMIN, BAKER)
def iniciar_tanda(id):
    with transaction() as db:
        batch = require(one(db, "SELECT estado,receta_id,cantidad FROM tandas WHERE id=:id FOR UPDATE", id=id))
        if batch["estado"] in ("Completada", "Interrumpida"):
            abort(409, "La tanda ya está cerrada.")
        if batch["estado"] == "En proceso":
            return {"estado": "En proceso"}
        items = rows(db, """SELECT ingrediente_id,cantidad FROM receta_ingredientes
            WHERE receta_id=:id ORDER BY ingrediente_id""", id=batch["receta_id"])
        faltantes = []
        for item in items:
            ingrediente = require(one(db, "SELECT nombre,unidad FROM ingredientes WHERE id=:id FOR UPDATE",
                                      id=item["ingrediente_id"]))
            disponible = one(db, """SELECT COALESCE(SUM(saldo),0) cantidad FROM lotes_ingrediente
                WHERE ingrediente_id=:id AND caducidad>=:hoy""", id=item["ingrediente_id"], hoy=today())["cantidad"]
            comprometido = one(db, """SELECT COALESCE(SUM(t.cantidad*r.cantidad),0) cantidad
                FROM tandas t JOIN receta_ingredientes r ON r.receta_id=t.receta_id
                WHERE t.estado='En proceso' AND r.ingrediente_id=:id""", id=item["ingrediente_id"])["cantidad"]
            faltante = item["cantidad"] * batch["cantidad"] + comprometido - disponible
            if faltante > 0:
                faltantes.append(f"{ingrediente['nombre']}: {faltante.normalize():f} {ingrediente['unidad']}")
        if faltantes:
            abort(409, "Insumos insuficientes para iniciar. Faltan " + ", ".join(faltantes) + ".")
        run(db, "UPDATE tandas SET estado='En proceso' WHERE id=:id", id=id)
    return {"estado": "En proceso"}


@bp.post("/<int:id>/completar")
@allow(ADMIN, BAKER)
def completar_tanda(id):
    data = body()
    waste = integer(data, "merma", minimum=0, maximum=100_000)
    extra = integer({"extras": data.get("extras", 0)}, "extras", minimum=0, maximum=100_000)
    with transaction() as db:
        batch = require(one(db, """SELECT t.*,r.producto_id,r.rendimiento FROM tandas t
            JOIN recetas r ON r.id=t.receta_id WHERE t.id=:id FOR UPDATE OF t""", id=id))
        expected = batch["cantidad"] * batch["rendimiento"]
        if batch["estado"] == "Completada":
            if waste != batch["merma"] or expected + extra - waste != batch["aceptadas"]:
                abort(409, "La tanda se completó con un resultado distinto.")
            return {"estado": "Completada", "aceptadas": batch["aceptadas"]}
        if batch["estado"] != "En proceso":
            abort(409, "Inicia la tanda antes de registrar el resultado.")
        accepted = expected + extra - waste
        if accepted < 0:
            abort(400, "La merma no puede superar las piezas producidas.")
        run(db, "SELECT id FROM productos WHERE id=:id FOR UPDATE", id=batch["producto_id"])
        items = ingredientes_tanda(db, batch["receta_id"], batch["cantidad"])
        descontar(db, id, {item["ingrediente_id"]: item["previsto"] for item in items})
        run(db, "UPDATE productos SET existencias=existencias+:pieces WHERE id=:id",
            pieces=accepted, id=batch["producto_id"])
        run(db, "INSERT INTO movimientos_producto (producto_id,piezas,evento) VALUES (:id,:qty,:event)",
            id=batch["producto_id"], qty=accepted, event=f"tanda:{id}")
        run(db, "UPDATE tandas SET estado='Completada',merma=:waste,aceptadas=:accepted WHERE id=:id",
            waste=waste, accepted=accepted, id=id)
    return {"estado": "Completada", "aceptadas": accepted}


def ingredientes_tanda(db, receta, cantidad):
    return rows(db, """SELECT r.ingrediente_id,i.nombre,i.unidad,r.cantidad*:cantidad previsto
        FROM receta_ingredientes r JOIN ingredientes i ON i.id=r.ingrediente_id
        WHERE r.receta_id=:receta ORDER BY r.ingrediente_id""", receta=receta, cantidad=cantidad)


def descontar(db, tanda, consumos):
    for id, cantidad in sorted(consumos.items()):
        if not cantidad:
            continue
        ingrediente = require(one(db, "SELECT nombre FROM ingredientes WHERE id=:id FOR UPDATE", id=id))
        lotes = rows(db, """SELECT id,saldo FROM lotes_ingrediente WHERE ingrediente_id=:id
            AND caducidad>=:hoy AND saldo>0 ORDER BY caducidad,id FOR UPDATE""", id=id, hoy=today())
        for lote in lotes:
            usado = min(cantidad, lote["saldo"])
            run(db, "UPDATE lotes_ingrediente SET saldo=saldo-:usado WHERE id=:id", usado=usado, id=lote["id"])
            run(db, """INSERT INTO movimientos_ingrediente (lote_id,cantidad,evento) VALUES (:id,:cantidad,:evento)""",
                id=lote["id"], cantidad=-usado, evento=f"tanda:{tanda}:lote:{lote['id']}")
            cantidad -= usado
            if not cantidad:
                break
        if cantidad:
            abort(409, f"Insumo vigente insuficiente: {ingrediente['nombre']}.")


@bp.get("/<int:id>/insumos")
@allow(ADMIN, BAKER)
def insumos(id):
    with transaction() as db:
        tanda = require(one(db, "SELECT receta_id,cantidad,estado FROM tandas WHERE id=:id", id=id))
        items = ingredientes_tanda(db, tanda["receta_id"], tanda["cantidad"])
        detalle = one(db, """SELECT t.motivo,t.creado,u.nombre usuario FROM interrupciones_tanda t
            JOIN usuarios u ON u.id=t.usuario_id WHERE t.tanda_id=:id""", id=id)
        consumos = rows(db, "SELECT ingrediente_id,cantidad FROM insumos_interrumpidos WHERE tanda_id=:id", id=id)
        return {"estado": tanda["estado"], "insumos": items, "interrupcion": detalle, "consumos": consumos}


@bp.post("/<int:id>/interrumpir")
@allow(ADMIN, BAKER)
def interrumpir(id):
    data = body()
    motivo = label(data, "motivo", 160)
    consumos = lines(data, "insumos", "ingrediente_id", lambda item: number(item, "cantidad", places=3))
    with transaction() as db:
        tanda = require(one(db, "SELECT receta_id,cantidad,estado FROM tandas WHERE id=:id FOR UPDATE", id=id))
        items = ingredientes_tanda(db, tanda["receta_id"], tanda["cantidad"])
        receta = {item["ingrediente_id"]: item for item in items}
        if set(consumos) != set(receta):
            abort(400, "Captura el consumo de cada ingrediente de la tanda.")
        for ingrediente, qty in consumos.items():
            item = receta[ingrediente]
            if qty > item["previsto"] or (item["unidad"] == "pza" and qty != round(qty)):
                abort(400, f"Revisa la cantidad utilizada de {item['nombre']}.")
        if tanda["estado"] == "Interrumpida":
            anterior = one(db, "SELECT motivo FROM interrupciones_tanda WHERE tanda_id=:id", id=id)
            guardados = rows(db, "SELECT ingrediente_id,cantidad FROM insumos_interrumpidos WHERE tanda_id=:id", id=id)
            if anterior["motivo"] == motivo and consumos == {r["ingrediente_id"]: r["cantidad"] for r in guardados}:
                return {"estado": "Interrumpida"}
            abort(409, "La tanda se interrumpió con otros datos.")
        if tanda["estado"] not in ("Programada", "En proceso"):
            abort(409, "La tanda ya está cerrada.")
        if tanda["estado"] == "Programada" and any(consumos.values()):
            abort(409, "Una tanda sin iniciar solo admite consumo de cero.")
        descontar(db, id, consumos)
        run(db, "INSERT INTO interrupciones_tanda (tanda_id,usuario_id,motivo) VALUES (:id,:usuario,:motivo)",
            id=id, usuario=g.user["id"], motivo=motivo)
        for ingrediente, qty in consumos.items():
            run(db, "INSERT INTO insumos_interrumpidos VALUES (:id,:ingrediente,:qty)",
                id=id, ingrediente=ingrediente, qty=qty)
        run(db, "UPDATE tandas SET estado='Interrumpida' WHERE id=:id", id=id)
    return {"estado": "Interrumpida"}
