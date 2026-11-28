from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID
from secrets import token_hex, token_urlsafe

from flask import abort, g, request
from werkzeug.security import check_password_hash

from ..usuarios.routes import PLACEHOLDER_HASH, validar_clave
from . import bp

from core import ADMIN, SELLER, LOCAL, allow, body, choice, digest, email, integer, label, lines, number, require
from database import one, rows, run, transaction
from database.queries import COLA_PRODUCCION

from ..finanzas.caja import registrar_movimiento
from .agenda import configuracion, leer_retiro, politica, validar_retiro
from .tarjetas import TARJETAS_PRUEBA, validar_tarjeta

METODOS_PAGO = ("Efectivo", "Transferencia", "Tarjeta", "Simulado")

MINIMUM = {"Menudeo": 250, "Mayoreo": 1000, "Venta libre": 0}
TRANSITIONS = {"Solicitado": ("Confirmado",), "Pendiente de producción": ("Confirmado",),
               "Confirmado": ("Listo",), "Listo": ("Entregado",)}


def importe_anticipo(total):
    return (total / 2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def partidas_pedido(db, id):
    return rows(db, """SELECT producto_id,nombre,piezas,precio FROM pedido_detalles
        WHERE pedido_id=:id ORDER BY producto_id""", id=id)


def bloquear_productos(db, products):
    return {id: require(one(db, """SELECT id,nombre,precio,existencias,activo FROM productos
        WHERE id=:id FOR UPDATE""", id=id)) for id in sorted(products)}


def faltantes(db, products, items):
    shortages = []
    for id, quantity in items.items():
        reserved = one(db, """SELECT COALESCE(SUM(piezas),0) reservado FROM reservas_producto
            WHERE producto_id=:id""", id=id)["reservado"]
        missing = quantity - (products[id]["existencias"] - reserved)
        if missing > 0:
            shortages.append({"producto": products[id]["nombre"], "piezas": int(missing)})
    return shortages


def comprobar_existencias(db, products, items):
    shortages = faltantes(db, products, items)
    if shortages:
        abort(409, f"Existencias disponibles insuficientes para {shortages[0]['producto']}.")


def event(db, id, status, operator):
    run(db, """INSERT INTO historial_pedido (pedido_id,estado,usuario_id)
        VALUES (:id,:status,:operator)""", id=id, status=status, operator=operator)


def entregar_piezas(db, id, items):
    for product, quantity in items.items():
        run(db, "UPDATE productos SET existencias=existencias-:quantity WHERE id=:product",
            product=product, quantity=quantity)
        run(db, "INSERT INTO movimientos_producto (producto_id,piezas,evento) VALUES (:id,:qty,:event)",
            id=product, qty=-quantity, event=f"pedido:{id}:producto:{product}")
    run(db, "DELETE FROM reservas_producto WHERE pedido_id=:id", id=id)



def registrar_costo_entrega(db, id):
    # Keep an estimate at delivery so a later purchase does not rewrite past margins.
    run(db, """INSERT INTO costos_entrega (pedido_id,costo_estimado)
        SELECT :id,CASE WHEN COUNT(*)=COUNT(r.id) THEN ROUND(SUM(d.piezas *
            (r.indirectos + COALESCE((SELECT SUM(ri.cantidad*i.costo)
                FROM receta_ingredientes ri JOIN ingredientes i ON i.id=ri.ingrediente_id
                WHERE ri.receta_id=r.id),0)) / r.rendimiento),2) END
        FROM pedido_detalles d LEFT JOIN recetas r ON r.producto_id=d.producto_id
            AND r.version=(SELECT MAX(rv.version) FROM recetas rv WHERE rv.producto_id=d.producto_id)
        WHERE d.pedido_id=:id""", id=id)


@bp.get("/recoleccion")
def disponibilidad_recoleccion():
    with transaction() as db:
        return politica(db, datetime.now(LOCAL))


@bp.get("/tarjetas-prueba")
def tarjetas_prueba():
    return {"datos": [{"id": id, "nombre": nombre} for id, nombre in TARJETAS_PRUEBA.items()]}


def datos_pago_simulado(tarjeta, total, venta_libre):
    if not tarjeta:
        return None
    importe = total if venta_libre else importe_anticipo(total)
    return {"tarjeta": TARJETAS_PRUEBA[tarjeta], "importe": importe, "saldo": total - importe}


@bp.get("/minimos")
def minimos():
    return MINIMUM


def sesion_cliente(db, data):
    token = data.get("sesion_cliente")
    if not isinstance(token, str) or len(token) != 43:
        abort(401, "Inicia sesión con tu cuenta para continuar.")
    account = one(db, """SELECT c.id,c.nombre,c.contacto,c.tipo,a.correo
        FROM sesiones_clientes s JOIN clientes c ON c.id=s.cliente_id
        JOIN cuentas_clientes a ON a.cliente_id=c.id
        WHERE s.token=:token AND s.expira>UTC_TIMESTAMP()""", token=digest(token))
    if not account:
        abort(401, "Inicia sesión nuevamente para usar tu cuenta.")
    return account


@bp.post("/cuenta/<accion>")
def acceso_cuenta(accion):
    if accion not in ("entrar", "registrar"):
        abort(404)
    data = body()
    address = email(data)
    with transaction() as db:
        if accion == "registrar":
            name = label(data, "nombre")
            hashed = validar_clave(data)
            client = run(db, """INSERT INTO clientes (nombre,contacto,tipo)
                VALUES (:name,:address,'Particular')""", name=name, address=address).lastrowid
            run(db, "INSERT INTO cuentas_clientes VALUES (:id,:address,:hashed)",
                id=client, address=address, hashed=hashed)
        else:
            account = one(db, "SELECT * FROM cuentas_clientes WHERE correo=:address", address=address)
            valid = check_password_hash(account["clave"] if account else PLACEHOLDER_HASH, label(data, "clave", 128))
            if not valid or not account:
                abort(401, "Correo o contraseña incorrectos.")
            client = account["cliente_id"]
        token = token_urlsafe(32)
        run(db, "DELETE FROM sesiones_clientes WHERE expira<=UTC_TIMESTAMP()")
        run(db, """INSERT INTO sesiones_clientes VALUES (:token,:id,UTC_TIMESTAMP()+INTERVAL 8 HOUR)""",
            token=digest(token), id=client)
        return {"token": token}


@bp.post("/cuenta/historial")
def historial_cuenta():
    with transaction() as db:
        account = sesion_cliente(db, body())
        orders = rows(db, """SELECT p.folio,p.estado,p.total,p.retiro,
            CASE WHEN p.operador_id IS NULL AND p.modalidad='Mostrador' THEN 'Venta libre' ELSE p.modalidad END modalidad,
            COALESCE(a.importe,0) anticipo,COALESCE(g.importe,0) pago,
            CASE WHEN p.estado='Cancelado' THEN 0 ELSE p.total-COALESCE(a.importe,0)-COALESCE(g.importe,0) END saldo
            FROM pedidos p LEFT JOIN anticipos a ON a.pedido_id=p.id LEFT JOIN pagos g ON g.pedido_id=p.id
            WHERE p.cliente_id=:id ORDER BY p.id DESC""", id=account["id"])
    return {"perfil": account, "pedidos": orders}


def detalle_cliente(db, id, folio):
    order = require(one(db, """SELECT p.id,p.folio,p.estado,p.total,p.retiro,
        CASE WHEN p.operador_id IS NULL AND p.modalidad='Mostrador' THEN 'Venta libre' ELSE p.modalidad END modalidad
        FROM pedidos p WHERE p.folio=:folio AND p.cliente_id=:id""", id=id, folio=folio))
    order_id = order.pop("id")
    order["partidas"] = partidas_pedido(db, order_id)
    order["cobros"] = rows(db, """SELECT 'Anticipo' concepto,importe,metodo,creado FROM anticipos WHERE pedido_id=:id
        UNION ALL SELECT 'Pago' concepto,importe,metodo,creado FROM pagos WHERE pedido_id=:id
        UNION ALL SELECT 'Devolución' concepto,-importe,metodo,creado FROM devoluciones_pedido WHERE pedido_id=:id
        UNION ALL SELECT CASE WHEN v.tipo='Método de pago' THEN 'Corrección de pago' ELSE 'Devolución' END,
            i.importe,i.metodo,v.creado FROM correcciones_venta v JOIN importes_correccion_venta i ON i.correccion_id=v.id
            WHERE v.pedido_id=:id ORDER BY creado""", id=order_id)
    order["saldo"] = 0 if order["estado"] in ("Cancelado", "Entregado") else order["total"] - sum(
        cobro["importe"] for cobro in order["cobros"])
    order["avisos"] = rows(db, """SELECT estado,creado FROM historial_pedido
        WHERE pedido_id=:id AND estado IN ('Confirmado','Listo','Entregado','Cancelado') ORDER BY id DESC""", id=order_id)
    order["incidencias"] = rows(db, """SELECT tipo,retiro_nuevo,creado FROM incidencias_pedido
        WHERE pedido_id=:id ORDER BY id DESC""", id=order_id)
    return order


@bp.post("/cuenta/pedidos/<folio>")
def detalle_pedido_cliente(folio):
    with transaction() as db:
        return detalle_cliente(db, sesion_cliente(db, body())["id"], folio)


@bp.post("/cuenta/pedidos/<folio>/pago")
def pago_cliente(folio):
    data = body()
    with transaction() as db:
        customer = sesion_cliente(db, data)
        order = require(one(db, """SELECT id,estado,total,modalidad FROM pedidos
            WHERE folio=:folio AND cliente_id=:cliente FOR UPDATE""", folio=folio, cliente=customer["id"]))
        if order["modalidad"] not in ("Mayoreo", "Menudeo"):
            abort(409, "Este pedido no admite una liquidación en línea.")
        payment = one(db, "SELECT pedido_id FROM pagos WHERE pedido_id=:id", id=order["id"])
        if not payment:
            validar_tarjeta(data)
            if order["estado"] not in ("Confirmado", "Listo"):
                abort(409, "El saldo se puede pagar cuando la panadería confirme el pedido.")
            anticipo = require(one(db, "SELECT importe FROM anticipos WHERE pedido_id=:id", id=order["id"]),
                               "El pedido no tiene un anticipo registrado.")
            saldo = order["total"] - anticipo["importe"]
            if saldo <= 0:
                abort(409, "Este pedido no tiene saldo pendiente.")
            run(db, "INSERT INTO pagos (pedido_id,importe,metodo) VALUES (:id,:saldo,'Tarjeta simulada')",
                id=order["id"], saldo=saldo)
            registrar_movimiento(db, order["id"], None, "Tarjeta simulada", "Saldo", saldo)
        return detalle_cliente(db, customer["id"], folio)


@bp.post("/cuenta/salir")
def cerrar_sesion_cliente():
    token = label(body(), "sesion_cliente", 43)
    with transaction() as db:
        run(db, "DELETE FROM sesiones_clientes WHERE token=:token", token=digest(token))
    return {"ok": True}


def crear_pedido(public):
    data = body()
    cliente = None
    if public:
        with transaction() as db:
            cliente = sesion_cliente(db, data)["id"]
    tarjeta = validar_tarjeta(data) if public else None
    mode = "Mostrador"
    items = lines(data, "partidas", "producto_id", lambda item: integer(item, "piezas", maximum=5000))
    reference = None
    metodo = "Efectivo"
    if not public:
        metodo = choice({"metodo": data.get("metodo", "Efectivo")}, "metodo", METODOS_PAGO)
        try:
            reference = str(UUID(label(data, "referencia", 36), version=4))
        except ValueError:
            abort(400, "Falta una referencia de cobro válida.")
    status = "Solicitado" if public else "Entregado"
    operator = None if public else g.user["id"]
    pickup = None
    if public and "referencia" in data:
        try:
            reference = str(UUID(label(data, "referencia", 36)))
        except ValueError:
            abort(400, "La referencia de la solicitud es inválida.")
    if public:
        pickup = leer_retiro(data)
        ahora = datetime.now(LOCAL).replace(tzinfo=None)
    with transaction() as db:
        if public:
            configuracion(db, bloquear=True)
        products = bloquear_productos(db, items)
        if reference and public:
            previo = one(db, """SELECT p.id,p.folio,p.total,p.estado,p.cliente_id,p.retiro,p.modalidad,s.tarjeta
                FROM pedidos p LEFT JOIN pagos_simulados_web s ON s.pedido_id=p.id
                WHERE p.referencia=:ref""", ref=reference)
            if previo:
                partidas = {fila["producto_id"]: fila["piezas"] for fila in partidas_pedido(db, previo["id"])}
                venta_libre = previo["modalidad"] == "Mostrador"
                if (previo["cliente_id"], previo["retiro"], partidas, previo["tarjeta"]) != (cliente, pickup, items, tarjeta):
                    abort(409, "La referencia ya corresponde a otra solicitud.")
                return {"folio": previo["folio"], "total": previo["total"], "estado": previo["estado"],
                        "modalidad": "Venta libre" if venta_libre else previo["modalidad"],
                        "retiro": pickup,
                        "anticipo_requerido": 0 if venta_libre or tarjeta else importe_anticipo(previo["total"]),
                        "pago_simulado": datos_pago_simulado(tarjeta, previo["total"], venta_libre)}
        if reference and not public:
            previous = one(db, """SELECT p.id,p.folio,p.total,p.estado,p.operador_id,g.metodo FROM pedidos p
                JOIN pagos g ON g.pedido_id=p.id WHERE p.referencia=:ref""", ref=reference)
            if previous:
                previous_items = {item["producto_id"]: item["piezas"] for item in partidas_pedido(db, previous["id"])}
                if previous["operador_id"] != operator or previous_items != items or previous["metodo"] != metodo:
                    abort(409, "La referencia de cobro ya corresponde a otra venta.")
                return {key: previous[key] for key in ("folio", "total", "estado")}, 200
        if any(not product["activo"] for product in products.values()):
            abort(409, "El pedido contiene un producto inactivo.")
        total = sum(products[id]["precio"] * pieces for id, pieces in items.items())
        venta_libre = public and total < MINIMUM["Menudeo"]
        if public:
            if total >= MINIMUM["Mayoreo"]:
                mode = "Mayoreo"
            elif not venta_libre:
                mode = "Menudeo"
            mismo_dia = pickup.date() == ahora.date()
            validar_retiro(db, pickup, mode, ahora, sum(items.values()))
            if mismo_dia:
                comprobar_existencias(db, products, items)
                status = "Confirmado"
            else:
                for product in products.values():
                    if not one(db, "SELECT id FROM recetas WHERE producto_id=:id LIMIT 1", id=product["id"]):
                        abort(409, f"{product['nombre']} solo se puede pedir para hoy.")
                status = "Pendiente de producción"
            if "total_esperado" in data and number(data, "total_esperado", places=2, maximum=9999999999) != total:
                abort(409, "El total del carrito cambió. Actualiza el catálogo antes de pagar.")
        else:
            comprobar_existencias(db, products, items)
        folio = "SJ-" + token_hex(6).upper()
        result = run(db, """INSERT INTO pedidos (folio,cliente_id,modalidad,estado,total,retiro,referencia,operador_id)
            VALUES (:folio,:customer,:mode,:status,:total,:pickup,:reference,:operator)""",
                     folio=folio, customer=cliente, mode="Mostrador" if venta_libre else mode,
                     status=status, total=total, pickup=pickup, reference=reference, operator=operator)
        id = result.lastrowid
        for product, pieces in items.items():
            run(db, """INSERT INTO pedido_detalles (pedido_id,producto_id,nombre,piezas,precio)
                VALUES (:id,:product,:name,:pieces,:price)""", id=id, product=product,
                name=products[product]["nombre"], pieces=pieces, price=products[product]["precio"])
        if public and status == "Confirmado":
            for product, pieces in items.items():
                run(db, "INSERT INTO reservas_producto VALUES (:id,:product,:pieces)", id=id, product=product, pieces=pieces)
        pago_simulado = datos_pago_simulado(tarjeta, total, venta_libre)
        if pago_simulado:
            run(db, "INSERT INTO pagos_simulados_web (pedido_id,tarjeta) VALUES (:id,:tarjeta)",
                id=id, tarjeta=tarjeta)
            if venta_libre:
                run(db, "INSERT INTO pagos (pedido_id,importe,metodo) VALUES (:id,:importe,'Tarjeta simulada')",
                    id=id, importe=pago_simulado["importe"])
            else:
                run(db, "INSERT INTO anticipos (pedido_id,importe,metodo) VALUES (:id,:importe,'Tarjeta simulada')",
                    id=id, importe=pago_simulado["importe"])
            registrar_movimiento(db, id, None, "Tarjeta simulada",
                                 "Pago" if venta_libre else "Anticipo", pago_simulado["importe"])
        if not public:
            entregar_piezas(db, id, items)
            run(db, "INSERT INTO pagos (pedido_id,importe,metodo) VALUES (:id,:total,:metodo)",
                id=id, total=total, metodo=metodo)
            registrar_movimiento(db, id, operator, metodo, "Venta de mostrador", total)
            registrar_costo_entrega(db, id)
        event(db, id, status, operator)
    response = dict(folio=folio, total=total, estado=status)
    if public:
        response.update(retiro=pickup, modalidad="Venta libre" if venta_libre else mode,
                        anticipo_requerido=0 if venta_libre or tarjeta else importe_anticipo(total),
                        pago_simulado=pago_simulado)
    return response, 201


@bp.post("/solicitar")
def solicitar_pedido():
    return crear_pedido(True)


@bp.post("/mostrador")
@allow(ADMIN, SELLER)
def registrar_venta_mostrador():
    return crear_pedido(False)


@bp.get("")
@allow(ADMIN, SELLER)
def listar_pedidos():
    customer_id = request.args.get("cliente")
    if customer_id is not None:
        customer_id = integer({"cliente": customer_id}, "cliente")
    query = request.args.get("buscar", "").strip()[:120]
    with transaction() as db:
        data = rows(db, """SELECT p.id,p.folio,c.nombre cliente,p.modalidad,p.estado,p.total,p.retiro,g.metodo metodo_pago,g.importe pago,
            a.importe anticipo,a.metodo metodo_anticipo
            FROM pedidos p LEFT JOIN clientes c ON c.id=p.cliente_id
            LEFT JOIN pagos g ON g.pedido_id=p.id
            LEFT JOIN anticipos a ON a.pedido_id=p.id
            WHERE (:customer IS NULL OR p.cliente_id=:customer)
            AND (:pending=0 OR p.estado IN ('Solicitado','Pendiente de producción','Confirmado','Listo'))
            AND (:q='' OR INSTR(p.folio,:q)>0 OR INSTR(c.nombre,:q)>0)
            ORDER BY CASE WHEN :pending=1 THEN p.retiro END, p.id DESC LIMIT 250""",
                    customer=customer_id, pending=request.args.get("filtro") == "pendientes", q=query)
    return {"datos": data}


@bp.get("/<int:id>")
@allow(ADMIN, SELLER)
def ver_pedido(id):
    with transaction() as db:
        order = require(one(db, """SELECT p.id,p.folio,p.modalidad,p.estado,p.total,p.retiro,c.nombre,c.contacto
            FROM pedidos p LEFT JOIN clientes c ON c.id=p.cliente_id WHERE p.id=:id""", id=id))
        order["partidas"] = partidas_pedido(db, id)
        order["pago"] = one(db, "SELECT importe,metodo,creado FROM pagos WHERE pedido_id=:id", id=id)
        order["anticipo"] = one(db, "SELECT importe,metodo FROM anticipos WHERE pedido_id=:id", id=id)
        order["incidencias"] = rows(db, """SELECT tipo,motivo,retiro_anterior,retiro_nuevo,referencia,creado
            FROM incidencias_pedido WHERE pedido_id=:id ORDER BY id DESC""", id=id)
        order["devoluciones"] = rows(db, """SELECT concepto,metodo,importe,creado
            FROM devoluciones_pedido WHERE pedido_id=:id ORDER BY concepto""", id=id)
        order["faltantes"] = []
        order["programacion"] = []
        if (order["retiro"] and order["retiro"].date() > datetime.now(LOCAL).date()
                and order["estado"] in ("Solicitado", "Pendiente de producción", "Confirmado")):
            order["programacion"] = rows(db, COLA_PRODUCCION + " WHERE pedido=:id ORDER BY producto",
                                         id=id, hoy=datetime.now(LOCAL).date())
            order["faltantes"] = [{"producto": f["producto"], "piezas": int(f["faltantes"])}
                                  for f in order["programacion"] if f["faltantes"]]
        elif order["estado"] in ("Solicitado", "Pendiente de producción"):
            items = {line["producto_id"]: line["piezas"] for line in order["partidas"]}
            order["faltantes"] = faltantes(db, bloquear_productos(db, items), items)
        order["historial"] = rows(db, "SELECT estado,creado FROM historial_pedido WHERE pedido_id=:id ORDER BY id",
                                 id=id)
    return order


@bp.post("/<int:id>/anticipo")
@allow(ADMIN, SELLER)
def registrar_anticipo(id):
    metodo = choice(body(), "metodo", METODOS_PAGO)
    with transaction() as db:
        order = require(one(db, "SELECT estado,total,modalidad FROM pedidos WHERE id=:id FOR UPDATE", id=id))
        anterior = one(db, "SELECT importe,metodo FROM anticipos WHERE pedido_id=:id", id=id)
        if anterior:
            if anterior["metodo"] != metodo:
                abort(409, "El anticipo ya está registrado con otro método.")
            return anterior
        if order["modalidad"] not in ("Menudeo", "Mayoreo") or order["estado"] not in ("Solicitado", "Pendiente de producción"):
            abort(409, "El pedido no admite un anticipo.")
        importe = importe_anticipo(order["total"])
        run(db, "INSERT INTO anticipos (pedido_id,importe,metodo) VALUES (:id,:importe,:metodo)",
            id=id, importe=importe, metodo=metodo)
        registrar_movimiento(db, id, g.user["id"], metodo, "Anticipo", importe)
    return {"importe": importe, "metodo": metodo}, 201


@bp.post("/<int:id>/pago")
@allow(ADMIN, SELLER)
def registrar_pago(id):
    metodo = choice(body(), "metodo", METODOS_PAGO)
    with transaction() as db:
        order = require(one(db, "SELECT estado,total FROM pedidos WHERE id=:id FOR UPDATE", id=id))
        payment = one(db, "SELECT metodo FROM pagos WHERE pedido_id=:id", id=id)
        if payment:
            if payment["metodo"] != metodo:
                abort(409, "Este pedido ya tiene un pago registrado con otro método.")
            return {"metodo": metodo}
        if order["estado"] != "Listo":
            abort(409, "El pedido debe estar listo antes de registrar el pago.")
        anticipo = one(db, "SELECT importe FROM anticipos WHERE pedido_id=:id", id=id)
        saldo = order["total"] - (anticipo["importe"] if anticipo else 0)
        run(db, "INSERT INTO pagos (pedido_id,importe,metodo) VALUES (:id,:total,:metodo)",
            id=id, total=saldo, metodo=metodo)
        registrar_movimiento(db, id, g.user["id"], metodo, "Saldo", saldo)
    return {"metodo": metodo}, 201


@bp.post("/<int:id>/estado")
@allow(ADMIN, SELLER)
def cambiar_estado(id):
    status = choice(body(), "estado", ("Confirmado", "Listo", "Entregado", "Cancelado"))
    if status == "Cancelado":
        abort(409, "Registra la cancelación como incidencia con su motivo.")
    with transaction() as db:
        order = require(one(db, "SELECT estado,total,retiro FROM pedidos WHERE id=:id FOR UPDATE", id=id))
        if order["estado"] == status:
            return {"estado": status}
        if status not in TRANSITIONS.get(order["estado"], ()):
            abort(409, "El pedido no puede pasar a ese estado.")
        payment = one(db, "SELECT pedido_id FROM pagos WHERE pedido_id=:id", id=id)
        if status == "Entregado" and not payment:
            abort(409, "Registra el pago antes de confirmar la entrega.")
        anticipo = one(db, "SELECT importe FROM anticipos WHERE pedido_id=:id", id=id)
        if status == "Confirmado" and not (anticipo or payment):
            abort(409, "Registra el anticipo del 50 % antes de confirmar el pedido.")
        mismo_dia = order["retiro"] is None or order["retiro"].date() <= datetime.now(LOCAL).date()
        if status == "Listo" and not mismo_dia:
            abort(409, "Marca el pedido listo el día de recolección para apartar pan de esa fecha.")
        if status in ("Listo", "Entregado") or (status == "Confirmado" and mismo_dia):
            items = {line["producto_id"]: line["piezas"] for line in partidas_pedido(db, id)}
            products = bloquear_productos(db, items)
            if status == "Entregado":
                entregar_piezas(db, id, items)
                registrar_costo_entrega(db, id)
            else:
                reservas = rows(db, "SELECT producto_id,piezas FROM reservas_producto WHERE pedido_id=:id", id=id)
                pendientes = items.copy()
                for reserva in reservas:
                    pendientes.pop(reserva["producto_id"], None)
                comprobar_existencias(db, products, pendientes)
                for product, quantity in pendientes.items():
                    run(db, """INSERT INTO reservas_producto (pedido_id,producto_id,piezas)
                        VALUES (:id,:product,:qty)""", id=id, product=product, qty=quantity)
        run(db, "UPDATE pedidos SET estado=:status WHERE id=:id", id=id, status=status)
        event(db, id, status, g.user["id"])
    return {"estado": status}


@bp.post("/<int:id>/incidencias")
@allow(ADMIN, SELLER)
def registrar_incidencia(id):
    data = body()
    tipo = choice(data, "tipo", ("Reprogramación", "Cancelación", "No recogido"))
    motivo = label(data, "motivo", 160)
    retiro = leer_retiro(data) if tipo == "Reprogramación" else None
    ahora = datetime.now(LOCAL).replace(tzinfo=None)
    with transaction() as db:
        pedido = require(one(db, "SELECT estado,retiro,modalidad FROM pedidos WHERE id=:id FOR UPDATE", id=id))
        if pedido["retiro"] is None or pedido["estado"] == "Entregado":
            abort(409, "El pedido no admite cambios de recolección.")
        if pedido["estado"] == "Cancelado":
            previa = one(db, """SELECT tipo,motivo,referencia FROM incidencias_pedido
                WHERE pedido_id=:id ORDER BY id DESC LIMIT 1""", id=id)
            if previa and previa["tipo"] == tipo and previa["motivo"] == motivo and previa["referencia"] == data.get("referencia"):
                return {"estado": "Cancelado"}
            abort(409, "El pedido ya está cancelado.")
        referencia = None
        if retiro:
            if retiro == pedido["retiro"]:
                return {"estado": pedido["estado"], "retiro": retiro}
            validar_retiro(db, retiro, pedido["modalidad"], ahora, sum(line["piezas"] for line in partidas_pedido(db, id)), pedido=id)
            if retiro.date() > ahora.date():
                items = {line["producto_id"]: line["piezas"] for line in partidas_pedido(db, id)}
                bloquear_productos(db, items)
                run(db, "DELETE FROM reservas_producto WHERE pedido_id=:id", id=id)
                if pedido["estado"] == "Listo":
                    pedido["estado"] = "Confirmado"
                    run(db, "UPDATE pedidos SET estado='Confirmado' WHERE id=:id", id=id)
                    event(db, id, "Confirmado", g.user["id"])
            run(db, "UPDATE pedidos SET retiro=:retiro WHERE id=:id", id=id, retiro=retiro)
        else:
            if tipo == "No recogido" and pedido["retiro"] >= ahora:
                abort(409, "Solo puedes marcar un pedido como no recogido después de su cita.")
            cobros = rows(db, """SELECT 'Anticipo' concepto,importe,metodo FROM anticipos WHERE pedido_id=:id
                UNION ALL SELECT 'Pago' concepto,importe,metodo FROM pagos WHERE pedido_id=:id""", id=id)
            if cobros:
                if g.user["rol"] != ADMIN:
                    abort(403, "Solicita a administración que autorice y registre la devolución.")
                if data.get("devuelto") is not True:
                    abort(409, "Confirma que se devolvieron todos los importes por sus métodos originales.")
                referencia = label(data, "referencia", 100)
            items = {line["producto_id"]: line["piezas"] for line in partidas_pedido(db, id)}
            bloquear_productos(db, items)
            for cobro in cobros:
                run(db, """INSERT INTO devoluciones_pedido (pedido_id,concepto,metodo,importe)
                    VALUES (:id,:concepto,:metodo,:importe)""", id=id, **cobro)
                registrar_movimiento(db, id, g.user["id"], cobro["metodo"], "Devolución", -cobro["importe"])
            run(db, "DELETE FROM reservas_producto WHERE pedido_id=:id", id=id)
            run(db, "UPDATE pedidos SET estado='Cancelado' WHERE id=:id", id=id)
            event(db, id, "Cancelado", g.user["id"])
        run(db, """INSERT INTO incidencias_pedido
            (pedido_id,usuario_id,tipo,motivo,retiro_anterior,retiro_nuevo,referencia)
            VALUES (:id,:usuario,:tipo,:motivo,:anterior,:retiro,:referencia)""",
            id=id, usuario=g.user["id"], tipo=tipo, motivo=motivo, anterior=pedido["retiro"],
            retiro=retiro, referencia=referencia)
    return {"estado": pedido["estado"] if retiro else "Cancelado", "retiro": retiro}
