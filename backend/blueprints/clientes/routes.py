from core import ADMIN, SELLER, choice, label

from ..catalog import registrar_catalogo
from . import bp


def datos_cliente(data):
    return dict(nombre=label(data, "nombre"), contacto=label(data, "contacto", 160),
                tipo=choice(data, "tipo", ("Particular", "Empresa")))


registrar_catalogo(bp, datos_cliente, """SELECT c.*,
    (SELECT COUNT(*) FROM pedidos p WHERE p.cliente_id=c.id) pedidos FROM clientes c LEFT JOIN cliente_duplicado d ON d.cliente_id=c.id WHERE d.cliente_id IS NULL ORDER BY nombre""",
    (ADMIN, SELLER), (ADMIN, SELLER))
