"""Tools de comparación del asistente (recorrido Asistir): `compare_products` y `get_related_products`.

Solo lectura. Los datos salen de `services/comparison.py` (SQLite en el momento): precio y stock nunca vienen del
índice ni del texto del modelo (RF-07). La tabla que ve el usuario la vuelve a armar el backend con
`compare_product_ids` de la respuesta final; esta tool le da al modelo los datos para explicar las diferencias.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.assistant.tools.base import ToolContext, ToolSpec
from app.services.catalog import CatalogError
from app.services.comparison import MAX_COMPARED, MAX_RELATED, MIN_COMPARED, build_comparison, related_products

PRODUCT_ID_PATTERN = r"^MN-[A-Z]{3}-\d{4}$"
ProductIdField = Field(pattern=PRODUCT_ID_PATTERN, description="ID tal como vino en una tool (ej. MN-HEA-0003).")

FIXED_ATTRIBUTES = {"Producto": "name", "Marca": "brand", "Precio": "price", "Disponibilidad": "availability", "Valoración": "rating", "Garantía": "warranty"}
MAX_MODEL_SPECS = 5
COMPARE_MODEL_FIELDS = frozenset({"products", "product_id", *FIXED_ATTRIBUTES.values(), "features", "attribute", "value"})
RELATED_MODEL_FIELDS = frozenset({"related", "product_id", "name", "brand", "relation_type", "current_price", "available", "message"})


class CompareProductsArgs(BaseModel):
    """Argumentos de compare_products."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_ids: list[str] = Field(
        min_length=MIN_COMPARED, max_length=MAX_COMPARED, description="Entre 2 y 4 IDs de productos a comparar, tal como vinieron en otra tool."
    )


class RelatedProductsArgs(BaseModel):
    """Argumentos de get_related_products."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: str = ProductIdField
    relation_type: Literal["alternative_to", "accessory_for", "often_bought_with"] | None = Field(
        default=None, description="alternative_to = alternativas; accessory_for = accesorios; often_bought_with = se compran juntos. Vacío = todos."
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


def _related(args: RelatedProductsArgs, ctx: ToolContext) -> dict[str, Any]:
    related = related_products(ctx.db, args.product_id, args.relation_type)
    result: dict[str, Any] = {"related": related}
    if not related:
        result["message"] = "No hay productos relacionados a la venta para ese producto."
    return result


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
    ToolSpec(
        name="get_related_products",
        description=(
            f"Devuelve hasta {MAX_RELATED} productos relacionados con uno (alternativas, accesorios o que se compran juntos), con precio y stock actuales. "
            "Usala cuando el usuario pide alternativas o accesorios de un producto concreto. No la uses para una búsqueda general."
        ),
        args_model=RelatedProductsArgs,
        handler=_related,
        model_fields=RELATED_MODEL_FIELDS,
        read_only=True,
    ),
]
