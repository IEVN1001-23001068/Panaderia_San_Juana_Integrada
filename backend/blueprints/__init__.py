def registrar_blueprints(app):
    from . import clientes, compras, costos, finanzas, ingredientes, inventario_pan, panel, pedidos, productos, produccion, proveedores, recetas, usuarios
    from .usuarios.cli import registrar_cli

    for module in (
        usuarios, ingredientes, productos, proveedores, clientes, recetas,
        costos, compras, produccion, pedidos, panel, inventario_pan, finanzas,
    ):
        app.register_blueprint(module.bp)
    registrar_cli(app)
