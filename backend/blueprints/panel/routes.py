from datetime import timedelta

from core import ADMIN, allow, today
from database import one, rows, transaction
from database.queries import COBROS, INGREDIENT_STOCK, PRODUCT_STOCK

from . import bp

@bp.get("")
@allow(ADMIN)
def consultar_panel():
    day = today()
    with transaction() as db:
        metrics = one(db, f"""SELECT
            (SELECT COUNT(*) FROM productos p WHERE activo=1) productos,
            (SELECT COUNT(*) FROM productos p WHERE activo=1 AND {PRODUCT_STOCK}>0) vitrina,
            (SELECT COUNT(*) FROM ingredientes i WHERE {INGREDIENT_STOCK}<i.minimo) insumos,
            (SELECT COUNT(*) FROM compras WHERE estado='Pendiente') compras,
            (SELECT COUNT(*) FROM pedidos WHERE estado IN ('Solicitado','Pendiente de producción','Confirmado','Listo')) pedidos,
            (SELECT COUNT(*) FROM tandas WHERE estado IN ('Programada','En proceso')) tandas,
            (SELECT COUNT(*) FROM clientes) clientes,(SELECT COUNT(*) FROM proveedores) proveedores,
            (SELECT COUNT(DISTINCT producto_id) FROM recetas) recetas,
            (SELECT COUNT(*) FROM usuarios WHERE activo=1) usuarios""", hoy=day)
        payments = one(db, f"""SELECT COALESCE(SUM(importe),0) ingresos,COUNT(*) tickets FROM ({COBROS}) cobros
            WHERE creado>=:start AND creado<:end AND metodo<>'Simulado'""", start=day, end=day + timedelta(days=1))
        profit = one(db, """SELECT COALESCE(SUM(p.total-c.costo_estimado),0) ganancia,
            COUNT(CASE WHEN c.costo_estimado IS NULL THEN 1 END) sin_costo
            FROM pedidos p JOIN pagos g ON g.pedido_id=p.id
            LEFT JOIN anticipos a ON a.pedido_id=p.id LEFT JOIN costos_entrega c ON c.pedido_id=p.id
            JOIN (SELECT pedido_id,MIN(creado) entregado FROM historial_pedido
                  WHERE estado='Entregado' GROUP BY pedido_id) h ON h.pedido_id=p.id
            WHERE g.importe+COALESCE(a.importe,0)>=p.total
              AND g.metodo<>'Simulado' AND h.entregado>=:start AND h.entregado<:end""",
                     start=day, end=day + timedelta(days=1))
        ajustes = one(db, """SELECT COALESCE(SUM(c.costo_recuperado+i.neto),0) ajuste
            FROM correcciones_venta c JOIN (SELECT correccion_id,SUM(importe) neto FROM importes_correccion_venta
            GROUP BY correccion_id) i ON i.correccion_id=c.id
            JOIN costos_entrega ce ON ce.pedido_id=c.pedido_id AND ce.costo_estimado IS NOT NULL
            WHERE c.tipo<>'Método de pago' AND c.creado>=:start AND c.creado<:end""",
                      start=day, end=day + timedelta(days=1))
        profit["ganancia"] += ajustes["ajuste"]
        recent = rows(db, """SELECT folio,modalidad,estado,total,retiro FROM pedidos
            WHERE estado IN ('Solicitado','Pendiente de producción','Confirmado','Listo') ORDER BY retiro,id LIMIT 5""")
        low = rows(db, f"""SELECT i.nombre,i.unidad,i.minimo,{INGREDIENT_STOCK} disponible
            FROM ingredientes i HAVING disponible<minimo ORDER BY i.nombre LIMIT 5""", hoy=day)
    return {"metricas": metrics | payments | profit, "pedidos": recent, "alertas": low, "fecha": day}
