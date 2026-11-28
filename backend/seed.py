import click
from datetime import timedelta

from core import today
from database import one, run, transaction

INGREDIENTS = [
    ("Harina de trigo", "kg", 30, "19.50", 95), ("Mantequilla", "kg", 12, "142.00", "8.5"),
    ("Azúcar", "kg", 20, "24.00", 48), ("Levadura fresca", "kg", 3, "78.00", "2.2"),
    ("Huevo", "pza", 90, "2.65", 210), ("Leche entera", "L", 15, "23.00", 26),
    ("Sal", "kg", 5, "15.00", 14), ("Agua", "L", 10, "1.00", 32),
    ("Aceite vegetal", "L", 5, "34.00", 10),
]
PRODUCTS = [
    ("Concha tradicional", "Pan dulce suave con cubierta de vainilla.", "16.00", 28, 12, 14,
     {0: ".650", 1: ".180", 2: ".200", 3: ".025", 4: 2, 5: ".240", 6: ".006"}),
    ("Bolillo", "Corteza dorada y miga suave, ideal para el desayuno.", "5.50", 64, 20, 10,
     {0: "1.000", 3: ".025", 6: ".020", 7: ".620"}),
    ("Dona azucarada", "Tierna por dentro, con un acabado de azúcar.", "18.00", 18, 12, 13,
     {0: ".500", 1: ".050", 2: ".140", 3: ".020", 4: 2, 5: ".250", 8: ".450"}),
    ("Cuernito", "Pan de mantequilla en capas, de textura ligera.", "20.00", 20, 12, 16,
     {0: ".550", 1: ".250", 2: ".045", 3: ".025", 5: ".250", 6: ".010"}),
    ("Oreja de hojaldre", "Hojaldre crujiente con azúcar caramelizada.", "17.00", 24, 16, 12,
     {0: ".500", 1: ".300", 2: ".160", 6: ".005", 7: ".240"}),
]


def registrar_semilla(app):
    @app.cli.command("datos-demo")
    def seed():
        with transaction() as db:
            marker = run(db, "INSERT IGNORE INTO semillas VALUES ('catalogo-demo-v1')")
            if not marker.rowcount:
                click.echo("Los datos de demostración ya se cargaron.")
                return
            ids = []
            for name, unit, minimum, cost, stock in INGREDIENTS:
                item = run(db, "INSERT INTO ingredientes (nombre,unidad,minimo,costo) VALUES (:n,:u,:m,:c)",
                           n=name, u=unit, m=minimum, c=cost).lastrowid
                ids.append(item)
                lot = run(db, "INSERT INTO lotes_ingrediente (ingrediente_id,saldo,caducidad) VALUES (:i,:s,:d)",
                          i=item, s=stock, d=today() + timedelta(days=60)).lastrowid
                run(db, "INSERT INTO movimientos_ingrediente (lote_id,cantidad,evento) VALUES (:l,:s,:e)",
                    l=lot, s=stock, e=f"demo:ingrediente:{item}")
            for name, description, price, stock, count, overhead, recipe in PRODUCTS:
                product = run(db, """INSERT INTO productos (nombre,descripcion,precio,existencias)
                    VALUES (:n,:d,:p,:s)""", n=name, d=description, p=price, s=stock).lastrowid
                run(db, "INSERT INTO movimientos_producto (producto_id,piezas,evento) VALUES (:id,:qty,:event)",
                    id=product, qty=stock, event=f"demo:producto:{product}")
                recipe_id = run(db, """INSERT INTO recetas (producto_id,version,rendimiento,indirectos)
                    VALUES (:id,1,:count,:overhead)""", id=product, count=count, overhead=overhead).lastrowid
                for ingredient, quantity in recipe.items():
                    run(db, "INSERT INTO receta_ingredientes VALUES (:r,:i,:q)",
                        r=recipe_id, i=ids[ingredient], q=quantity)
            supplier = run(db, """INSERT INTO proveedores (nombre,contacto,telefono,insumos)
                VALUES ('Abastos del Bajío · Demo','Mostrador de muestra','477 000 0000','Harina, azúcar y sal')""")
            order = run(db, "INSERT INTO compras (proveedor_id) VALUES (:id)", id=supplier.lastrowid)
            run(db, """INSERT INTO compra_detalles (compra_id,ingrediente_id,cantidad,caducidad,costo)
                VALUES (:order,:ingredient,15,:expires,19.50)""",
                order=order.lastrowid, ingredient=ids[0], expires=today() + timedelta(days=90))
        click.echo("Catálogo de demostración cargado.")
