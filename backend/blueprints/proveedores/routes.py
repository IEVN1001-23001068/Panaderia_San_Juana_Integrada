from core import ADMIN, label

from ..catalog import registrar_catalogo
from . import bp


def datos_proveedor(data):
    return dict(nombre=label(data, "nombre"), contacto=label(data, "contacto", 160),
                telefono=label(data, "telefono", 32), insumos=label(data, "insumos", 255))


registrar_catalogo(bp, datos_proveedor, "SELECT * FROM proveedores ORDER BY nombre", (ADMIN,), (ADMIN,))
