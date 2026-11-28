from decimal import Decimal

from core import ADMIN, allow
from database import rows, transaction
from database.queries import RECIPES, ingredientes_receta

from . import bp


@bp.get("")
@allow(ADMIN)
def informe_costos():
    with transaction() as db:
        data = rows(db, RECIPES + " ORDER BY p.id")
        for recipe in data:
            ingredients = ingredientes_receta(db, recipe["id"])
            supply = sum((item["cantidad"] * item["costo"] for item in ingredients), Decimal(0))
            total = supply + recipe["indirectos"]
            unit = total / recipe["rendimiento"]
            recipe.update(insumos=round(supply, 2), tanda=round(total, 2), unidad=round(unit, 2),
                          margen=round(100 * (recipe["precio"] - unit) / recipe["precio"], 1))
    return {"datos": data}
