from datetime import datetime, time, timedelta

from flask import abort

from core import ADMIN, LOCAL, allow, body, day, integer, label, today
from database import one, rows, run, transaction

from . import bp


def configuracion(db, bloquear=False):
    suffix = " FOR UPDATE" if bloquear else ""
    return one(db, """SELECT TIME_FORMAT(apertura,'%H:%i') apertura,TIME_FORMAT(cierre,'%H:%i') cierre,
        TIME_FORMAT(primera_tanda_hasta,'%H:%i') primera_tanda_hasta,TIME_FORMAT(corte,'%H:%i') corte,
        dias_primera_tanda,cupo_hora,c.piezas_dia FROM agenda_recoleccion a
        JOIN capacidad_recoleccion c ON c.id=a.id WHERE a.id=1""" + suffix)


def politica(db, ahora):
    cfg = configuracion(db)
    dias = cfg["dias_primera_tanda"]
    if dias and ahora.strftime("%H:%M") >= cfg["corte"]:
        dias += 1
    hoy = ahora.date()
    cierres = rows(db, "SELECT fecha,motivo FROM cierres_recoleccion WHERE fecha>=:hoy ORDER BY fecha", hoy=hoy)
    return cfg | {"hoy": hoy.isoformat(), "ahora": ahora.strftime("%Y-%m-%dT%H:%M"),
                  "manana_desde": (hoy + timedelta(days=dias)).isoformat(),
                  "tarde_desde": (hoy + timedelta(days=1)).isoformat(),
                  "cerrados": [r["fecha"].isoformat() for r in cierres]}


def leer_retiro(data):
    try:
        retiro = datetime.fromisoformat(label(data, "retiro", 16))
    except ValueError:
        abort(400, "Indica la fecha y hora de recolección.")
    if retiro.tzinfo:
        abort(400, "Usa la hora local de León.")
    return retiro


def validar_retiro(db, retiro, modalidad, ahora, piezas, pedido=0):
    cfg = configuracion(db, bloquear=True)
    hora = retiro.strftime("%H:%M")
    if retiro <= ahora:
        abort(400, "Elige una fecha y hora de recolección futuras.")
    if not cfg["apertura"] <= hora < cfg["cierre"]:
        abort(400, f"Elige una hora entre {cfg['apertura']} y antes de las {cfg['cierre']}.")
    dias = cfg["dias_primera_tanda"] if hora < cfg["primera_tanda_hasta"] else 0
    if dias and ahora.strftime("%H:%M") >= cfg["corte"]:
        dias += 1
    if modalidad == "Mayoreo":
        dias = max(dias, 1)
    if retiro.date() < ahora.date() + timedelta(days=dias):
        abort(400, "El horario requiere más anticipación. Elige una fecha posterior.")
    if one(db, "SELECT fecha FROM cierres_recoleccion WHERE fecha=:fecha", fecha=retiro.date()):
        abort(409, "La panadería está cerrada en la fecha elegida.")
    bloque = retiro.replace(minute=0, second=0)
    cupo = one(db, """SELECT COUNT(*) usados FROM pedidos WHERE id<>:pedido AND estado<>'Cancelado'
        AND retiro>=:inicio AND retiro<:fin""", pedido=pedido, inicio=bloque, fin=bloque + timedelta(hours=1))
    if cupo["usados"] >= cfg["cupo_hora"]:
        abort(409, "El horario está lleno. Elige otra hora.")

    inicio = retiro.replace(hour=0, minute=0, second=0)
    programadas = one(db, """SELECT COALESCE(SUM(d.piezas),0) piezas FROM pedidos p
        JOIN pedido_detalles d ON d.pedido_id=p.id WHERE p.id<>:pedido AND p.estado<>'Cancelado'
        AND p.retiro>=:inicio AND p.retiro<:fin""", pedido=pedido, inicio=inicio, fin=inicio+timedelta(days=1))
    if programadas["piezas"] + piezas > cfg["piezas_dia"]:
        abort(409, "El pedido rebasa la capacidad de piezas para ese día. Elige otra fecha o ajusta el pedido.")


@bp.get("/agenda")
@allow(ADMIN)
def consultar_agenda():
    with transaction() as db:
        return {"horario": configuracion(db),
                "cierres": rows(db, "SELECT fecha,motivo FROM cierres_recoleccion ORDER BY fecha")}


@bp.put("/agenda")
@allow(ADMIN)
def guardar_agenda():
    data = body()
    horario = {}
    for campo in ("apertura", "cierre", "primera_tanda_hasta", "corte"):
        valor = label(data, campo, 5)
        try:
            hora = time.fromisoformat(valor)
        except ValueError:
            abort(400, "Usa horas con formato HH:MM.")
        if len(valor) != 5 or hora.tzinfo:
            abort(400, "Usa horas con formato HH:MM.")
        horario[campo] = valor
    if not horario["apertura"] <= horario["primera_tanda_hasta"] <= horario["cierre"] or horario["apertura"] == horario["cierre"]:
        abort(400, "Ajusta la apertura, el cierre y el fin de la primera tanda.")
    horario["dias"] = integer(data, "dias_primera_tanda", minimum=0, maximum=7)
    horario["cupo"] = integer(data, "cupo_hora", maximum=500)
    piezas = integer(data, "piezas_dia", maximum=100000)
    with transaction() as db:
        configuracion(db, bloquear=True)
        run(db, """UPDATE agenda_recoleccion SET apertura=:apertura,cierre=:cierre,
            primera_tanda_hasta=:primera_tanda_hasta,corte=:corte,dias_primera_tanda=:dias,cupo_hora=:cupo
            WHERE id=1""", **horario)
        run(db, "UPDATE capacidad_recoleccion SET piezas_dia=:piezas WHERE id=1", piezas=piezas)
    return {"ok": True}


@bp.post("/agenda/cierres")
@allow(ADMIN)
def cerrar_dia():
    data = body()
    fecha = day(data, "fecha")
    motivo = label(data, "motivo", 160)
    with transaction() as db:
        configuracion(db, bloquear=True)
        if one(db, """SELECT id FROM pedidos WHERE retiro>=:inicio AND retiro<:fin
            AND estado NOT IN ('Entregado','Cancelado') LIMIT 1""", inicio=fecha, fin=fecha + timedelta(days=1)):
            abort(409, "Resuelve o reprograma los pedidos de este día antes de cerrarlo.")
        run(db, """INSERT INTO cierres_recoleccion (fecha,motivo) VALUES (:fecha,:motivo)
            ON DUPLICATE KEY UPDATE motivo=:motivo""", fecha=fecha, motivo=motivo)
    return {"ok": True}


@bp.post("/agenda/reabrir")
@allow(ADMIN)
def reabrir_dia():
    fecha = day(body(), "fecha")
    with transaction() as db:
        configuracion(db, bloquear=True)
        run(db, "DELETE FROM cierres_recoleccion WHERE fecha=:fecha", fecha=fecha)
    return {"ok": True}
