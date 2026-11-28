from datetime import date, timedelta
from decimal import Decimal

from flask import abort, request

from core import ADMIN, allow, body, label, number, require, today
from database import one, rows, run, transaction
from database.queries import COBROS

from . import bp


def fecha(valor):
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        abort(400, "Indica una fecha válida.")


def datos_gasto():
    datos = body()
    dia = fecha(datos.get("fecha"))
    if dia > today():
        abort(400, "La fecha del gasto no puede ser futura.")
    return {"concepto": label(datos, "concepto", 160), "categoria": label(datos, "categoria", 70),
            "importe": number(datos, "importe", Decimal("0.01")), "fecha": dia}


@bp.get("")
@allow(ADMIN)
def resumen():
    inicio = fecha(request.args["desde"]) if "desde" in request.args else today().replace(day=1)
    fin = fecha(request.args["hasta"]) if "hasta" in request.args else today()
    if inicio > fin or fin > today():
        abort(400, "Elige un periodo válido que termine hoy o antes.")
    periodo = {"inicio": inicio, "fin": fin, "fin_exclusivo": fin + timedelta(days=1)}
    with transaction() as db:
        pagos = rows(db, f"""SELECT metodo,COUNT(*) cantidad,SUM(importe) importe FROM ({COBROS}) cobros
            WHERE creado>=:inicio AND creado<:fin_exclusivo GROUP BY metodo ORDER BY metodo""", **periodo)
        gastos = rows(db, """SELECT id,concepto,categoria,importe,fecha,anulado FROM gastos
            WHERE fecha BETWEEN :inicio AND :fin ORDER BY fecha DESC,id DESC""", **periodo)
        compra = one(db, """SELECT COALESCE(SUM(importe),0) importe FROM (
            SELECT COALESCE(r.cantidad/pc.unidades_por_caja*pc.costo_caja,r.cantidad*cd.costo) importe,
                e.creado FROM lotes_recepcion r JOIN entregas_compra e ON e.id=r.entrega_id
                JOIN compra_detalles cd ON cd.id=r.detalle_id
                LEFT JOIN presentaciones_compra pc ON pc.detalle_id=cd.id
            UNION ALL
            SELECT COALESCE(pc.cajas*pc.costo_caja,cd.cantidad*cd.costo),c.creado
                FROM compras c JOIN compra_detalles cd ON cd.compra_id=c.id
                LEFT JOIN presentaciones_compra pc ON pc.detalle_id=cd.id
                WHERE c.estado='Recibida' AND NOT EXISTS(SELECT 1 FROM entregas_compra e WHERE e.compra_id=c.id)
            ) recepciones WHERE creado>=:inicio AND creado<:fin_exclusivo""", **periodo)
    ingresos = sum((pago["importe"] for pago in pagos if pago["metodo"] != "Simulado"), Decimal(0))
    egresos = sum((gasto["importe"] for gasto in gastos if not gasto["anulado"]), Decimal(0))
    return {"ingresos": ingresos, "egresos": egresos, "compras": round(compra["importe"], 2),
            "pagos": pagos, "gastos": gastos, "desde": inicio, "hasta": fin}


@bp.post("/gastos")
@allow(ADMIN)
def registrar_gasto():
    with transaction() as db:
        nuevo = run(db, """INSERT INTO gastos (concepto,categoria,importe,fecha)
            VALUES (:concepto,:categoria,:importe,:fecha)""", **datos_gasto())
        return {"id": nuevo.lastrowid}, 201


@bp.put("/gastos/<int:id>")
@allow(ADMIN)
def editar_gasto(id):
    with transaction() as db:
        gasto = require(one(db, "SELECT anulado FROM gastos WHERE id=:id FOR UPDATE", id=id))
        if gasto["anulado"]:
            abort(409, "El gasto está anulado.")
        run(db, """UPDATE gastos SET concepto=:concepto,categoria=:categoria,importe=:importe,fecha=:fecha
            WHERE id=:id""", id=id, **datos_gasto())
    return {"ok": True}


@bp.post("/gastos/<int:id>/anular")
@allow(ADMIN)
def anular_gasto(id):
    with transaction() as db:
        require(one(db, "SELECT id FROM gastos WHERE id=:id FOR UPDATE", id=id))
        run(db, "UPDATE gastos SET anulado=TRUE WHERE id=:id", id=id)
    return {"ok": True}
