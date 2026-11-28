"""Ejecuta estas pruebas en una base MySQL vacía. La suite crea sus propios datos de demostración."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4

from werkzeug.security import generate_password_hash

from app import create_app
from core import LOCAL, today
from database import one, run, transaction


DEMO_CARD = {"titular": "Cliente de prueba", "numero": "4242424242424242", "vencimiento": "12/30", "cvv": "123"}


class IntegracionPanaderia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = os.getenv("TEST_DATABASE_URL", "")
        if not url or not url.partition("?")[0].endswith("/san_juana_test"):
            raise RuntimeError("Configura TEST_DATABASE_URL con una base vacía llamada san_juana_test.")
        cls.app = create_app({"TESTING": True, "DATABASE_URL": url})
        runner = cls.app.test_cli_runner()
        for command in ("migrar", "datos-demo"):
            result = runner.invoke(args=[command])
            if result.exit_code:
                raise result.exception
            if "ya se cargaron" in result.output:
                raise RuntimeError("Usa una base de pruebas vacía para iniciar la suite.")
        cls.client = cls.app.test_client()
        cls.auth = {}
        with cls.app.app_context(), transaction() as db:
            for role in ("Administrador", "Panadero", "Vendedor"):
                email = role.lower() + "@sanjuana.test"
                password = token_urlsafe(20)
                run(db, "INSERT INTO usuarios (nombre,correo,rol,clave) VALUES (:r,:c,:r,:p)",
                    r=role, c=email, p=generate_password_hash(password))
                cls.auth[role] = (email, password)
        for role, (email, password) in cls.auth.items():
            result = cls.client.post("/api/sesion", json={"correo": email, "clave": password})
            cls.auth[role] = {"Authorization": "Bearer " + result.json["token"]}
        result = cls.client.post("/api/finanzas/caja/abrir", json={"inicial":100}, headers=cls.auth["Administrador"])
        if result.status_code != 201:
            raise RuntimeError(result.get_data(as_text=True))

    def api(self, method, path, data=None, role="Administrador", code=200):
        response = self.client.open("/api/" + path, method=method, json=data, headers=self.auth.get(role, {}))
        self.assertEqual(response.status_code, code, response.get_data(as_text=True))
        return response.json

    def obtener_producto(self, name):
        return next(row for row in self.api("GET", "productos/publico", role=None)["datos"] if row["nombre"] == name)

    def cuenta_cliente(self):
        return self.api("POST", "pedidos/cuenta/registrar",
                        {"nombre": "Compra de prueba", "correo": f"{uuid4()}@pruebas.test",
                         "clave": token_urlsafe(20)}, role=None)["token"]

    def simular_dia_recoleccion(self, pedido):
        with self.app.app_context(), transaction() as db:
            run(db, "UPDATE pedidos SET retiro=:retiro WHERE id=:id",
                id=pedido, retiro=datetime.now(LOCAL).replace(tzinfo=None))

    def test_catalogo_minimo_historial_y_reserva(self):
        product = self.obtener_producto("Bolillo")
        pickup = (datetime.now(LOCAL) + timedelta(days=2)).replace(hour=10, minute=0)
        base = dict(sesion_cliente=self.cuenta_cliente(), tarjeta=DEMO_CARD, retiro=pickup.strftime("%Y-%m-%dT%H:%M"))
        order_url = "pedidos/solicitar"
        self.api("POST", order_url, base | {"tarjeta": None, "partidas": [{"producto_id": product["id"], "piezas": 1}]},
                 role=None, code=400)
        # Una combinación de panes alcanza el umbral de mayoreo.
        other = self.obtener_producto("Cuernito")
        lines = [{"producto_id": product["id"], "piezas": 54},
                 {"producto_id": other["id"], "piezas": 16},
                 {"producto_id": self.obtener_producto("Oreja de hojaldre")["id"], "piezas": 24}]
        solicitud = base | {"partidas": lines, "referencia": str(uuid4())}
        self.api("POST", order_url, solicitud | {"sesion_cliente": None}, role=None, code=401)
        order = self.api("POST", order_url, solicitud, role=None, code=201)
        self.assertEqual(order["total"], "1025.00")
        self.assertEqual(order["modalidad"], "Mayoreo")
        self.assertEqual(self.api("POST", order_url, solicitud, role=None)["folio"], order["folio"])
        self.api("POST", order_url, solicitud | {"sesion_cliente": self.cuenta_cliente()},
                 role=None, code=409)
        tracked = self.api("POST", "pedidos/cuenta/historial",
                           {"sesion_cliente": base["sesion_cliente"]}, role=None)["pedidos"]
        self.assertEqual([pedido["folio"] for pedido in tracked], [order["folio"]])
        record = next(row for row in self.api("GET", "pedidos?filtro=pendientes")["datos"]
                      if row["folio"] == order["folio"])
        path = "pedidos/" + str(record["id"]) + "/estado"
        self.assertEqual(order["pago_simulado"]["importe"], "512.50")
        self.api("POST", path, {"estado": "Confirmado"})
        self.assertEqual(self.obtener_producto("Bolillo")["disponible"], product["disponible"])
        self.api("POST", path, {"estado": "Listo"}, code=409)
        self.simular_dia_recoleccion(record["id"])
        self.api("POST", path, {"estado": "Listo"})
        sale = dict(referencia=str(uuid4()), partidas=[{"producto_id": product["id"], "piezas": 12}])
        self.api("POST", "pedidos/mostrador", sale, role="Vendedor", code=409)
        self.api("POST", path, {"estado": "Entregado"}, code=409)
        pago = path.removesuffix("/estado") + "/pago"
        self.api("POST", pago, {"metodo": "Transferencia"}, role="Vendedor", code=201)
        self.api("POST", pago, {"metodo": "Transferencia"}, role="Vendedor")
        self.api("POST", path, {"estado": "Cancelado"}, code=409)
        self.api("POST", path, {"estado": "Entregado"})
        self.api("POST", path, {"estado": "Entregado"})
        self.api("POST", path, {"estado": "Confirmado"}, code=409)

    def test_cliente_liquida_y_ventas_no_anticipan_ganancia(self):
        producto = self.obtener_producto("Concha tradicional")
        cliente = self.cuenta_cliente()
        retiro = (datetime.now(LOCAL) + timedelta(days=2)).strftime("%Y-%m-%dT10:00")
        metrics = self.api("GET", "panel")["metricas"]
        pedido = self.api("POST", "pedidos/solicitar", {
            "sesion_cliente": cliente, "tarjeta": DEMO_CARD, "retiro": retiro,
            "partidas": [{"producto_id": producto["id"], "piezas": 20}],
        }, role=None, code=201)
        self.assertEqual(pedido["estado"], "Pendiente de producción")
        row = next(row for row in self.api("GET", "pedidos")["datos"] if row["folio"] == pedido["folio"])
        self.api("POST", f"pedidos/{row['id']}/estado", {"estado": "Confirmado"})
        venta = self.api("GET", "panel")["metricas"]
        self.assertEqual(float(venta["ingresos"]) - float(metrics["ingresos"]),
                         float(pedido["pago_simulado"]["importe"]))
        self.assertEqual(venta["ganancia"], metrics["ganancia"])
        url = f"pedidos/cuenta/pedidos/{pedido['folio']}"
        self.api("POST", url, {"sesion_cliente": self.cuenta_cliente()}, role=None, code=404)
        detail = self.api("POST", url, {"sesion_cliente": cliente}, role=None)
        self.assertEqual(detail["partidas"][0]["piezas"], 20)
        pago = {"sesion_cliente": cliente, "tarjeta": DEMO_CARD}
        self.api("POST", url + "/pago", pago | {"tarjeta": DEMO_CARD | {"cvv": "999"}},
                 role=None, code=400)
        self.assertEqual(self.api("POST", url + "/pago", pago, role=None)["saldo"], "0.00")
        self.assertEqual(len(self.api("POST", url + "/pago", pago, role=None)["cobros"]), 2)
        self.simular_dia_recoleccion(row["id"])
        self.api("POST", f"pedidos/{row['id']}/estado", {"estado": "Listo"})
        self.api("POST", f"pedidos/{row['id']}/pago", {"metodo": "Tarjeta"}, code=409)
        cobrado = self.api("GET", "panel")["metricas"]
        self.assertEqual(float(cobrado["ingresos"]) - float(metrics["ingresos"]), float(pedido["total"]))
        self.assertEqual(cobrado["ganancia"], metrics["ganancia"])
        self.api("POST", f"pedidos/{row['id']}/estado", {"estado": "Entregado"})
        self.assertGreater(float(self.api("GET", "panel")["metricas"]["ganancia"]), float(metrics["ganancia"]))

    def test_corrige_costo_de_caja_sin_cambiar_existencia(self):
        supplier = self.api("GET", "proveedores")["datos"][0]["id"]
        def huevo():
            return next(i for i in self.api("GET", "ingredientes")["datos"] if i["nombre"] == "Huevo")
        before = huevo()
        purchase = self.api("POST", "compras", {"proveedor_id": supplier, "partidas": [{
            "ingrediente_id": before["id"], "presentacion": "Caja", "cantidad": 2,
            "unidades_por_caja": 12, "costo": 120, "caducidad": (today() + timedelta(days=5)).isoformat(),
        }]}, code=201)["id"]
        self.api("POST", f"compras/{purchase}/recibir", {})
        self.assertEqual(float(huevo()["disponible"]) - float(before["disponible"]), 24)
        detail_url = f"compras/{purchase}/partidas"
        item = self.api("GET", detail_url)["partidas"][0]
        url = detail_url + f"/{item['id']}/costo"
        correction = {"costo": 60, "costo_anterior": 120, "motivo": "Factura corregida"}
        self.api("PUT", url, correction)
        self.api("PUT", url, correction)
        self.assertEqual(float(huevo()["disponible"]) - float(before["disponible"]), 24)
        self.assertEqual(huevo()["costo"], "5.00")
        self.assertEqual(len(self.api("GET", detail_url)["historial"]), 1)
        self.api("PUT", url, correction | {"costo": 72}, code=409)
        self.api("PUT", url, correction | {"costo": 120, "costo_anterior": 60})
        self.assertEqual(huevo()["costo"], "10.00")

    def test_finanzas_y_pan(self):
        self.api("GET", "finanzas", role="Vendedor", code=403)
        anterior = float(self.api("GET", "finanzas")["egresos"])
        gasto = {"concepto": "Limpieza", "categoria": "Mantenimiento", "importe": "52.50",
                 "fecha": today().isoformat()}
        id = self.api("POST", "finanzas/gastos", gasto, code=201)["id"]
        self.assertEqual(float(self.api("GET", "finanzas")["egresos"]), anterior + 52.5)
        self.api("PUT", f"finanzas/gastos/{id}", gasto | {"importe": "50"})
        self.assertEqual(float(self.api("GET", "finanzas")["egresos"]), anterior + 50)
        self.api("POST", f"finanzas/gastos/{id}/anular", {})
        self.assertEqual(float(self.api("GET", "finanzas")["egresos"]), anterior)
        pan = self.api("GET", "inventario-pan", role="Panadero")["datos"][0]
        movimientos = self.api("GET", f"inventario-pan/movimientos?producto={pan['id']}", role="Vendedor")
        self.assertTrue(all(movimiento["nombre"] == pan["nombre"] for movimiento in movimientos["datos"]))

    def test_pedido_sin_existencias_indica_faltantes(self):
        producto = self.obtener_producto("Bolillo")
        retiro = (datetime.now(LOCAL) + timedelta(days=2)).strftime("%Y-%m-%dT10:00")
        solicitud = {"sesion_cliente":self.cuenta_cliente(),
                     "tarjeta":DEMO_CARD, "retiro":retiro,
                     "partidas":[{"producto_id":producto["id"],"piezas":500}]}
        pedido = self.api("POST", "pedidos/solicitar", solicitud, role=None, code=201)
        self.assertEqual(pedido["estado"], "Pendiente de producción")
        fila = next(row for row in self.api("GET", "pedidos?filtro=pendientes")["datos"]
                    if row["folio"] == pedido["folio"])
        detalle = self.api("GET", f"pedidos/{fila['id']}", role="Vendedor")
        self.assertEqual(detalle["faltantes"], [{"producto":"Bolillo","piezas":500}])
        self.api("POST", f"pedidos/{fila['id']}/estado", {"estado":"Confirmado"})
        self.simular_dia_recoleccion(fila["id"])
        self.api("POST", f"pedidos/{fila['id']}/estado", {"estado":"Listo"}, code=409)

    def test_recepcion_unica_de_compra_concurrente(self):
        difference = 15
        inventory = self.api("GET", "ingredientes")["datos"]
        before = next(item for item in inventory if item["nombre"] == "Harina de trigo")
        purchase = self.api("GET", "compras?filtro=pendientes")["datos"][0]

        def receive():
            with self.app.test_client() as client:
                return client.post(f"/api/compras/{purchase['id']}/recibir", json={}, headers=self.auth["Administrador"]).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = [future.result() for future in [pool.submit(receive), pool.submit(receive)]]
        self.assertEqual(statuses, [200, 200])
        inventory = self.api("GET", "ingredientes")["datos"]
        after = next(item for item in inventory if item["id"] == before["id"])
        self.assertEqual(float(after["disponible"]) - float(before["disponible"]), difference)

    def test_permisos_por_rol_y_cors(self):
        preflight = {"Origin": "http://localhost:4200", "Access-Control-Request-Method": "POST",
                     "Access-Control-Request-Headers": "authorization,content-type"}
        permitted = self.client.options("/api/pedidos/mostrador", headers=preflight)
        self.assertEqual(permitted.headers["Access-Control-Allow-Origin"], preflight["Origin"])
        self.assertIn("authorization", permitted.headers["Access-Control-Allow-Headers"])
        forbidden = self.client.options("/api/pedidos/mostrador", headers=preflight | {"Origin": "https://invalid.test"})
        self.assertNotIn("Access-Control-Allow-Origin", forbidden.headers)
        self.api("GET", "usuarios", role=None, code=401)
        self.api("GET", "usuarios", role="Vendedor", code=403)
        self.api("POST", "recetas", {}, role="Vendedor", code=403)
        self.api("PUT", "productos/1", {}, role="Panadero", code=403)
        self.assertNotIn("costo", self.api("GET", "ingredientes", role="Panadero")["datos"][0])
        self.assertEqual(self.api("GET", "panel")["metricas"]["productos"], 5)

    def test_precio_de_venta_fijo_y_reintentos_de_mostrador(self):
        product = self.obtener_producto("Concha tradicional")
        sale = dict(referencia=str(uuid4()), partidas=[{"producto_id": product["id"], "piezas": 1}])
        result = self.api("POST", "pedidos/mostrador", sale, role="Vendedor", code=201)
        self.assertEqual(self.api("POST", "pedidos/mostrador", sale, role="Vendedor"), result)
        self.assertEqual(self.obtener_producto("Concha tradicional")["disponible"], product["disponible"] - 1)
        path = "productos/" + str(product["id"])
        self.api("PUT", path, product | {"activo": True, "precio": "16.50"})
        row = next(row for row in self.api("GET", "pedidos")["datos"] if row["folio"] == result["folio"])
        self.assertEqual(self.api("GET", f"pedidos/{row['id']}")["partidas"][0]["precio"], "16.00")

    def test_tandas_completas_con_version_y_lotes_vigentes(self):
        recipes = self.api("GET", "recetas", role="Panadero")["datos"]
        bolillo = next(recipe for recipe in recipes if recipe["nombre"] == "Bolillo")
        self.assertIn("Agua", [item["nombre"] for item in bolillo["ingredientes"]])
        recipe = next(recipe for recipe in recipes if recipe["nombre"] == "Dona azucarada")
        path = f"recetas/{recipe['id']}/simular"
        simulated = self.api("POST", path, {"piezas": 8}, role="Panadero")
        self.assertEqual((simulated["tandas"], simulated["sobrantes"]), (1, 4))
        batch = dict(receta_id=recipe["id"], cantidad=1, programada=today().isoformat())
        id = self.api("POST", "produccion", batch, role="Panadero", code=201)["id"]
        self.api("POST", f"produccion/{id}/iniciar", {}, role="Panadero")
        self.api("POST", "recetas", recipe | {"indirectos": 13, "rendimiento": 14}, code=201)
        current = self.obtener_producto("Dona azucarada")
        first = self.api("POST", f"produccion/{id}/completar", {"merma": 2, "extras": 3}, role="Panadero")
        self.assertEqual(first["aceptadas"], 13)
        self.assertEqual(self.api("POST", f"produccion/{id}/completar", {"merma": 2, "extras": 3}, role="Panadero"), first)
        self.assertEqual(self.obtener_producto("Dona azucarada")["disponible"], current["disponible"] + 13)

        id = self.api("POST", "produccion", batch, role="Panadero", code=201)["id"]
        self.api("POST", f"produccion/{id}/iniciar", {}, role="Panadero")
        with self.app.app_context(), transaction() as db:
            oil = one(db, "SELECT id FROM ingredientes WHERE nombre='Aceite vegetal'")
            run(db, "UPDATE lotes_ingrediente SET caducidad=:expired WHERE ingrediente_id=:id",
                expired=today() - timedelta(days=1), id=oil["id"])
            flour = one(db, "SELECT SUM(saldo) saldo FROM lotes_ingrediente WHERE ingrediente_id=1")
        self.api("POST", f"produccion/{id}/completar", {"merma": 0}, role="Panadero", code=409)
        with self.app.app_context(), transaction() as db:
            self.assertEqual(flour, one(db, "SELECT SUM(saldo) saldo FROM lotes_ingrediente WHERE ingrediente_id=1"))


    def test_reversion_de_venta_cuadra_caja_y_existencias(self):
        stock = self.obtener_producto("Cuernito")
        before = self.api("GET", "panel")["metricas"]
        caja = self.api("GET", "finanzas/caja")["activo"]
        venta = self.api("POST", "pedidos/mostrador", {"referencia":str(uuid4()), "metodo":"Efectivo",
            "partidas":[{"producto_id":stock["id"],"piezas":3}]}, role="Vendedor", code=201)
        pedido = self.api("GET", f"pedidos?buscar={venta['folio']}")["datos"][0]
        url = f"pedidos/{pedido['id']}/correcciones"
        metodo = {"tipo":"Método de pago","motivo":"Mal capturado","referencia":str(uuid4()),
                  "concepto":"Pago","metodo":"Efectivo","nuevo_metodo":"Tarjeta","importe":"60.00"}
        self.api("POST", url, metodo, role="Vendedor", code=403)
        self.api("POST", url, metodo, code=201)
        self.api("POST", url, metodo)
        parcial = {"tipo":"Devolución","motivo":"Devolución de muestra","referencia":str(uuid4()),
                   "partidas":[{"producto_id":stock["id"],"piezas":2,"reintegradas":1}]}
        self.api("POST", url, parcial, code=201)
        self.api("POST", url, parcial)
        self.assertEqual(self.obtener_producto("Cuernito")["disponible"], stock["disponible"] - 2)
        correcciones = self.api("GET", url)
        self.assertEqual(correcciones["cobros"], [{"concepto":"Pago","metodo":"Tarjeta","importe":"20.00"}])
        self.assertEqual(float(self.api("GET", "panel")["metricas"]["ingresos"]) - float(before["ingresos"]), 20)
        self.api("POST", url, parcial | {"referencia":str(uuid4())}, code=409)
        anular = {"tipo":"Anulación","motivo":"Registro duplicado","referencia":str(uuid4()),
                  "partidas":[{"producto_id":stock["id"],"piezas":1,"reintegradas":1}]}
        self.api("POST", url, anular, code=201)
        self.assertEqual(self.api("GET", f"pedidos/{pedido['id']}")["estado"], "Cancelado")
        self.assertEqual(self.obtener_producto("Cuernito")["disponible"], stock["disponible"] - 1)
        self.assertEqual(self.api("GET", "panel")["metricas"]["ingresos"], before["ingresos"])
        final = self.api("GET", "finanzas/caja")["activo"]
        self.assertEqual(final["efectivo_esperado"], caja["efectivo_esperado"])
        self.assertEqual(float(final["metodos"]["Tarjeta"]), float(caja["metodos"].get("Tarjeta", 0)))

    def test_pedido_futuro_se_cubre_con_tanda_del_dia(self):
        stock = self.obtener_producto("Bolillo")
        dia = today() + timedelta(days=7)
        pedido = self.api("POST", "pedidos/solicitar", {"sesion_cliente":self.cuenta_cliente(),
            "tarjeta":DEMO_CARD,"retiro":f"{dia}T14:00","partidas":[{"producto_id":stock["id"],"piezas":15}]},
            role=None, code=201)
        self.assertEqual(self.obtener_producto("Bolillo")["disponible"], stock["disponible"])
        def cola():
            return next(f for f in self.api("GET", "produccion/cola", role="Panadero")["datos"]
                        if f["folio"] == pedido["folio"])
        self.assertEqual(int(cola()["compromiso"]), 15)
        self.assertEqual(int(cola()["faltantes"]), 15)
        receta = next(r for r in self.api("GET", "recetas", role="Panadero")["datos"] if r["nombre"] == "Bolillo")
        tanda = self.api("POST", "produccion", {"receta_id":receta["id"],"cantidad":1,"programada":str(dia)},
                         role="Panadero", code=201)["id"]
        self.assertEqual(int(cola()["en_plan"]), 15)
        datos = self.api("GET", f"produccion/{tanda}/insumos", role="Panadero")
        cero = [{"ingrediente_id":i["ingrediente_id"],"cantidad":0} for i in datos["insumos"]]
        self.api("POST", f"produccion/{tanda}/interrumpir", {"motivo":"Plan reasignado","insumos":cero}, role="Panadero")
        self.assertEqual(int(cola()["faltantes"]), 15)

    def test_interrupcion_descuenta_solo_consumo_declarado(self):
        receta = next(r for r in self.api("GET", "recetas", role="Panadero")["datos"] if r["nombre"] == "Bolillo")
        def harina():
            return next(i for i in self.api("GET", "ingredientes")["datos"] if i["nombre"] == "Harina de trigo")
        before_stock = self.obtener_producto("Bolillo")["disponible"]
        before = float(harina()["disponible"])
        id = self.api("POST", "produccion", {"receta_id":receta["id"],"cantidad":1,"programada":str(today())},
                      role="Panadero", code=201)["id"]
        ruta = f"produccion/{id}"
        datos = self.api("GET", ruta + "/insumos", role="Panadero")
        payload = {"motivo":"Horno detenido","insumos":[
            {"ingrediente_id":i["ingrediente_id"],"cantidad":0.4 if i["nombre"] == "Harina de trigo" else 0}
            for i in datos["insumos"]]}
        self.api("POST", ruta + "/interrumpir", payload, role="Panadero", code=409)
        self.api("POST", ruta + "/iniciar", {}, role="Panadero")
        self.api("POST", ruta + "/interrumpir", payload, role="Panadero")
        self.api("POST", ruta + "/interrumpir", payload, role="Panadero")
        self.api("POST", ruta + "/completar", {"merma":0}, role="Panadero", code=409)
        self.assertAlmostEqual(before - float(harina()["disponible"]), 0.4)
        self.assertEqual(self.obtener_producto("Bolillo")["disponible"], before_stock)
        self.assertEqual(self.api("GET", ruta + "/insumos", role="Panadero")["interrupcion"]["motivo"], "Horno detenido")

    def test_turno_completo_con_incidencias(self):
        caja = self.api("GET", "finanzas/caja", role="Vendedor")["activo"]
        self.api("GET", "finanzas/caja", role="Panadero", code=403)
        self.api("POST", "finanzas/caja/abrir", {"inicial": 100}, role="Vendedor", code=409)
        dia = today() + timedelta(days=3)
        config = self.api("GET", "pedidos/agenda")["horario"]
        self.api("PUT", "pedidos/agenda", config | {"cupo_hora": 1})
        self.api("POST", "pedidos/agenda/cierres", {"fecha": dia.isoformat(), "motivo": "Cierre de prueba"})
        producto = self.obtener_producto("Bolillo")
        token = self.cuenta_cliente()
        cuenta = {"sesion_cliente": token}
        data = cuenta | {"partidas": [{"producto_id": producto["id"], "piezas": 2}],
                         "tarjeta": DEMO_CARD, "retiro": f"{dia}T13:10"}
        self.api("POST", "pedidos/solicitar", data, role=None, code=409)
        self.api("POST", "pedidos/agenda/reabrir", {"fecha": dia.isoformat()})
        pedido = self.api("POST", "pedidos/solicitar", data, role=None, code=201)
        self.api("POST", "pedidos/solicitar", data | {"retiro": f"{dia}T13:50"}, role=None, code=409)
        self.api("PUT", "pedidos/agenda", config | {"cupo_hora": 1, "piezas_dia": 2})
        self.api("POST", "pedidos/solicitar", data | {"retiro": f"{dia}T14:50"}, role=None, code=409)
        folio = pedido["folio"]
        fila = self.api("GET", f"pedidos?buscar={folio}", role="Vendedor")["datos"][0]
        self.assertEqual(fila["folio"], folio)
        ruta = f"pedidos/{fila['id']}"
        self.api("POST", ruta + "/incidencias", {"tipo": "Reprogramación", "motivo": "Cambio solicitado",
                 "retiro": f"{dia}T15:00"}, role="Vendedor")
        detalle = self.api("POST", f"pedidos/cuenta/pedidos/{folio}", cuenta, role=None)
        self.assertEqual(detalle["retiro"], f"{dia}T15:00:00")
        self.assertEqual(detalle["incidencias"][0]["tipo"], "Reprogramación")
        self.api("POST", ruta + "/incidencias", {"tipo": "No recogido", "motivo": "Verificación temprana"}, code=409)
        self.api("POST", ruta + "/estado", {"estado": "Confirmado"}, role="Vendedor")
        self.simular_dia_recoleccion(fila["id"])
        self.api("POST", ruta + "/estado", {"estado": "Listo"}, role="Vendedor")
        detalle = self.api("POST", f"pedidos/cuenta/pedidos/{folio}", cuenta, role=None)
        self.assertEqual(detalle["avisos"][0]["estado"], "Listo")

        stock_url = f"inventario-pan/{producto['id']}/ajuste"
        fisico = next(p for p in self.api("GET", "inventario-pan")["datos"] if p["id"] == producto["id"])["existencias"]
        ajuste = {"anterior": fisico, "existencia": 0, "motivo": "Pan de ayer", "referencia": str(uuid4())}
        self.api("POST", stock_url, ajuste, code=409)
        cancelar = {"tipo": "Cancelación", "motivo": "Solicitud del cliente", "devuelto": True, "referencia": "Prueba-0123"}
        self.api("POST", ruta + "/incidencias", cancelar, role="Vendedor", code=403)
        self.api("POST", ruta + "/incidencias", cancelar)
        self.api("POST", ruta + "/incidencias", cancelar)
        detalle = self.api("POST", f"pedidos/cuenta/pedidos/{folio}", cuenta, role=None)
        self.assertEqual(detalle["estado"], "Cancelado")
        self.assertEqual(detalle["saldo"], 0)
        self.assertEqual(len([p for p in detalle["cobros"] if p["concepto"] == "Devolución"]), 1)
        self.api("POST", stock_url, ajuste | {"existencia": fisico - 1}, code=201)
        self.api("POST", stock_url, ajuste | {"existencia": fisico - 1})

        no_recogido = self.api("POST", "pedidos/solicitar", data, role=None, code=201)
        id_ausente = self.api("GET", f"pedidos?buscar={no_recogido['folio']}")["datos"][0]["id"]
        with self.app.app_context(), transaction() as db:
            run(db, "UPDATE pedidos SET retiro=DATE_SUB(NOW(),INTERVAL 1 HOUR) WHERE id=:id", id=id_ausente)
        self.api("POST", f"pedidos/{id_ausente}/incidencias", cancelar | {
            "tipo": "No recogido", "motivo": "Terminó el horario de recolección", "referencia": "Prueba-0124"})
        self.assertEqual(self.api("GET", f"pedidos/{id_ausente}")["incidencias"][0]["tipo"], "No recogido")

        proveedor = self.api("GET", "proveedores")["datos"][0]["id"]
        harina = next(i for i in self.api("GET", "ingredientes")["datos"] if i["nombre"] == "Harina de trigo")
        orden = self.api("POST", "compras", {"proveedor_id": proveedor, "partidas": [{
            "ingrediente_id": harina["id"], "cantidad": 10, "unidades_por_caja": 2.5, "presentacion": "Caja",
            "costo": 50, "caducidad": dia.isoformat(),
        }]}, code=201)["id"]
        url = f"compras/{orden}"
        partida = self.api("GET", url + "/partidas")["partidas"][0]
        recibir = lambda n: {"partidas": [{"detalle_id": partida["id"], "cantidad": n, "caducidad": dia.isoformat()}],
                              "referencia": str(uuid4())}
        recepcion = recibir(8)
        self.assertEqual(self.api("POST", url + "/recibir", recepcion)["estado"], "Pendiente")
        self.api("POST", url + "/recibir", recepcion)
        self.assertEqual(self.api("GET", url + "/partidas")["partidas"][0]["recibida"], "20.000")
        self.api("POST", url + "/recibir", recibir(3), code=400)
        self.assertEqual(self.api("POST", url + "/recibir", recibir(2))["estado"], "Recibida")
        self.assertEqual(len(self.api("GET", url + "/partidas")["entregas"]), 2)

        receta = next(r for r in self.api("GET", "recetas", role="Panadero")["datos"] if r["nombre"] == "Bolillo")
        tanda = {"receta_id": receta["id"], "programada": today().isoformat()}
        tanda_id = self.api("POST", "produccion", tanda | {"cantidad": 100}, role="Panadero", code=201)["id"]
        self.api("POST", f"produccion/{tanda_id}/iniciar", {}, role="Panadero", code=409)
        tanda_id = self.api("POST", "produccion", tanda | {"cantidad": 1}, role="Panadero", code=201)["id"]
        self.api("POST", f"produccion/{tanda_id}/iniciar", {}, role="Panadero")
        self.api("POST", f"produccion/{tanda_id}/completar", {"merma": 2, "extras": 1}, role="Panadero")
        self.api("GET", "produccion/cola", role="Panadero")

        caja_url = f"finanzas/caja/{caja['id']}"
        self.api("POST", "pedidos/mostrador", {"partidas": [{"producto_id": producto["id"], "piezas": 2}],
                 "metodo": "Tarjeta", "referencia": str(uuid4())}, role="Vendedor", code=201)
        self.api("POST", caja_url + "/movimientos", {"tipo": "Retiro de efectivo", "importe": 20,
                 "motivo": "Gasto pagado de caja", "referencia": str(uuid4())}, role="Vendedor", code=201)
        caja = self.api("GET", caja_url, role="Vendedor")
        self.assertEqual(caja["metodos"]["Tarjeta"], "11.00")
        self.assertTrue(any(m["folio"] == folio and m["concepto"] == "Devolución" for m in caja["movimientos"]))
        cierre = {"efectivo": caja["efectivo_esperado"], "tarjeta": caja["metodos"]["Tarjeta"],
                  "transferencia": caja["metodos"].get("Transferencia", 0), "ultimo_movimiento": caja["movimientos"][-1]["id"]}
        self.api("POST", caja_url + "/cerrar", cierre | {"ultimo_movimiento": 0}, role="Vendedor", code=409)
        self.api("POST", caja_url + "/cerrar", cierre | {"efectivo": 0}, role="Vendedor", code=400)
        self.assertIsNotNone(self.api("POST", caja_url + "/cerrar", cierre, role="Vendedor")["cierre"])
        self.api("POST", "pedidos/mostrador", {"partidas": [{"producto_id": producto["id"], "piezas": 1}],
                 "metodo": "Efectivo", "referencia": str(uuid4())}, role="Vendedor", code=409)


if __name__ == "__main__":
    unittest.main(verbosity=2)
