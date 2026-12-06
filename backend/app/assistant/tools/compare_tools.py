"""Tool de comparación del asistente (recorrido Asistir): `compare_products`.

`get_related_products` quedó fuera del alcance de la entrega (D-29).

Solo lectura. Los datos salen de `services/comparison.py` (SQLite en el momento): precio y stock nunca vienen del
índice ni del texto del modelo (RF-07). La tabla que ve el usuario la vuelve a armar el backend con
`compare_product_ids` de la respuesta final; esta tool le da al modelo los datos para explicar las diferencias.
"""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.assistant.tools.base import ToolContext, ToolSpec
from app.services.catalog import CatalogError
from app.services.comparison import MAX_COMPARED, MIN_COMPARED, build_comparison

PRODUCT_ID_PATTERN = r"^MN-[A-Z]{3}-\d{4}$"
FIXED_ATTRIBUTES = {"Producto": "name", "Marca": "brand", "Precio": "price", "Disponibilidad": "availability", "Valoración": "rating", "Garantía": "warranty"}
MAX_MODEL_SPECS = 5
COMPARE_MODEL_FIELDS = frozenset({"products", "product_id", *FIXED_ATTRIBUTES.values(), "features", "attribute", "value"})


class CompareProductsArgs(BaseModel):
    """Argumentos de compare_products."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_ids: list[Annotated[str, Field(pattern=PRODUCT_ID_PATTERN)]] = Field(
        min_length=MIN_COMPARED, max_length=MAX_COMPARED, description="Entre 2 y 4 IDs de productos a comparar, tal como vinieron en otra tool."
    )


def _compare(args: CompareProductsArgs, ctx: ToolContext) -> dict[str, Any]:
    comparison = build_comparison(ctx.db, args.product_ids)
    if comparison is None:
        raise CatalogError("Para comparar hacen falta al menos 2 productos que existan. Buscalos primero con search_products.")
    # Una entrada por producto: las claves con IDs no sobreviven a la compactación de D-22, y las listas se cortan a 5,
    # así que los datos fijos van como campos y `features` lleva solo las specs.
    rows = {row.attribute: row.values for row in comparison.rows}
    specs = [row for row in comparison.rows if row.attribute not in FIXED_ATTRIBUTES][:MAX_MODEL_SPECS]
    return {
        "products": [
            {
                "product_id": product_id,
                **{key: rows.get(attribute, {}).get(product_id) for attribute, key in FIXED_ATTRIBUTES.items()},
                "features": [{"attribute": row.attribute, "value": row.values.get(product_id)} for row in specs],
            }
            for product_id in comparison.product_ids
        ]
    }



TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="compare_products",
        description=(
            "Compara de 2 a 4 productos: marca, precio y stock actuales, valoración, garantía y specs en común. "
            "Usala cuando el usuario pide comparar o elegir entre productos que ya aparecieron. No la uses para buscar: para eso está search_products."
        ),
        args_model=CompareProductsArgs,
        handler=_compare,
        model_fields=COMPARE_MODEL_FIELDS,
        read_only=True,
    ),
]
