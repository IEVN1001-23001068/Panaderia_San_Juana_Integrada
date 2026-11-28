from . import rows


PRODUCT_STOCK = """CAST(p.existencias - COALESCE((SELECT SUM(r.piezas) FROM reservas_producto r
    WHERE r.producto_id=p.id),0) AS SIGNED)"""
INGREDIENT_STOCK = """COALESCE((SELECT SUM(l.saldo) FROM lotes_ingrediente l
    WHERE l.ingrediente_id=i.id AND l.caducidad>=:hoy),0)"""
RECIPES = """SELECT r.id, r.producto_id, p.nombre, r.version, r.rendimiento, r.indirectos, p.precio
    FROM recetas r JOIN productos p ON p.id=r.producto_id WHERE r.version=(
        SELECT MAX(rv.version) FROM recetas rv WHERE rv.producto_id=r.producto_id)"""


def ingredientes_receta(db, id):
    return rows(db, """SELECT i.id ingrediente_id,i.nombre,i.unidad,i.costo,d.cantidad
        FROM receta_ingredientes d JOIN ingredientes i ON i.id=d.ingrediente_id
        WHERE d.receta_id=:id ORDER BY i.id""", id=id)


COBROS = """SELECT metodo,importe,creado FROM pagos
    UNION ALL SELECT metodo,importe,creado FROM anticipos
    UNION ALL SELECT metodo,-importe,creado FROM devoluciones_pedido
    UNION ALL SELECT i.metodo,i.importe,c.creado FROM importes_correccion_venta i
        JOIN correcciones_venta c ON c.id=i.correccion_id"""


COLA_PRODUCCION = """WITH demanda AS (
            SELECT o.folio,o.retiro,o.id pedido,p.nombre producto,p.id producto_id,d.piezas,
                COALESCE((SELECT r.piezas FROM reservas_producto r
                    WHERE r.pedido_id=o.id AND r.producto_id=p.id),0) reservadas,
                CASE WHEN DATE(o.retiro)<=:hoy THEN p.existencias-COALESCE((SELECT SUM(r.piezas) FROM reservas_producto r
                    WHERE r.producto_id=p.id),0) ELSE COALESCE((SELECT SUM(t.cantidad*r.rendimiento)
                    FROM tandas t JOIN recetas r ON r.id=t.receta_id WHERE r.producto_id=p.id
                    AND t.programada=DATE(o.retiro) AND t.estado IN ('Programada','En proceso')),0) END disponibles
            FROM pedidos o JOIN pedido_detalles d ON d.pedido_id=o.id JOIN productos p ON p.id=d.producto_id
            WHERE o.retiro IS NOT NULL AND o.estado IN ('Solicitado','Pendiente de producción','Confirmado','Listo')
        ), acumulada AS (
            SELECT *,SUM(piezas-reservadas) OVER(PARTITION BY producto_id,GREATEST(DATE(retiro),:hoy) ORDER BY retiro,pedido) total
            FROM demanda
        ), proyeccion AS (SELECT pedido,folio,retiro,producto,piezas,reservadas,
            CASE WHEN DATE(retiro)>:hoy THEN piezas-reservadas ELSE 0 END compromiso,
            CASE WHEN DATE(retiro)>:hoy THEN LEAST(piezas-reservadas,GREATEST(0,disponibles-total+piezas-reservadas)) ELSE 0 END en_plan,
            GREATEST(0,total-disponibles)-GREATEST(0,total-piezas+reservadas-disponibles) faltantes
            FROM acumulada) SELECT * FROM proyeccion"""
