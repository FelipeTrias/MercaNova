"""Tools de catálogo del asistente (recorrido Descubrir): `search_products` y `get_product_details`.

Las dos son de solo lectura y llaman a services (`services/search.py`, `services/catalog.py`), nunca a la base
directo. Cada una declara `model_fields`: los campos del resultado que ve el modelo (contexto mínimo, D-22).
"""

from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.assistant.tools.base import ToolContext, ToolSpec
from app.rag.ingest import SearchIndex, get_search_index
from app.services import catalog, search
from app.services.catalog import MAX_PRICE_FILTER, CatalogScope

# Campos que ve el modelo (D-22). Se aplican a las claves de los dicts en cualquier nivel.
SEARCH_MODEL_FIELDS = frozenset(
    {"products", "product_id", "name", "brand", "category", "current_price", "available", "recommended_for", "not_recommended_for", "ranking", "message"}
)
MAX_EXCLUDED_BRANDS = 5
DETAIL_MODEL_FIELDS = frozenset(
    {
        "product_id", "name", "brand", "category", "subcategory", "short_description", "active",
        "current_price", "available", "stock_status", "recommended_for", "not_recommended_for", "key_features",
        "warranty_months", "return_days", "specs", "group", "value", "unit",
    }
)  # fmt: skip


class SearchProductsArgs(BaseModel):
    """Argumentos de search_products."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=200, description="Qué busca el usuario, en inglés (el catálogo está en inglés). Ej: 'comfortable headphones for video calls'.")
    category: str | None = Field(default=None, max_length=100, description="Categoría exacta en inglés si el usuario la dijo (ej. 'Headphones', 'Monitors'). Omitila si no estás seguro.")
    brand: str | None = Field(default=None, max_length=100, description="Marca, solo si el usuario la pidió.")
    exclude_brands: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=MAX_EXCLUDED_BRANDS, description="Marcas que el usuario NO quiere. Ej: 'un mouse, pero no de Kairo' → ['Kairo']."
    )
    min_price: float | None = Field(default=None, ge=0, le=MAX_PRICE_FILTER, allow_inf_nan=False, description="Precio mínimo en USD.")
    max_price: float | None = Field(default=None, ge=0, le=MAX_PRICE_FILTER, allow_inf_nan=False, description="Presupuesto máximo en USD, solo si el usuario dijo uno. No lo inventes.")
    in_stock_only: bool = Field(default=False, description="true para traer solo productos con stock.")
    for_air_travel: bool = Field(default=False, description="true si el usuario pide opciones para viajar en avión.")
    recommended_use: str | None = Field(default=None, min_length=1, max_length=60, description="Uso exacto en inglés según la ficha, por ejemplo music.")
    target_price: float | None = Field(default=None, ge=0, le=MAX_PRICE_FILTER, allow_inf_nan=False, description="Precio objetivo cuando el usuario pide uno distinto del tope. Con orden por relevancia, el objetivo por defecto es max_price.")
    left_handed: bool = Field(default=False, description="true si el usuario necesita un mouse apto para zurdos.")
    sort: Literal["relevance", "price_asc", "price_desc"] = Field(
        default="relevance", description="'price_asc' si pide los más baratos, 'price_desc' si pide los más caros; si no, 'relevance'."
    )


class GetProductDetailsArgs(BaseModel):
    """Argumentos de get_product_details."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: str = Field(min_length=1, pattern=r"^MN-[A-Z]{3}-\d{4}$", description="ID del producto tal como vino en una tool (ej. MN-HEA-0003).")


# Arma las tools con un índice dado (tests) o con el índice por defecto de la app.
def make_catalog_tools(index_factory: Callable[[], SearchIndex] = get_search_index) -> list[ToolSpec]:
    """Devuelve [search_products, get_product_details] listas para registrar."""

    def _search(args: SearchProductsArgs, ctx: ToolContext) -> dict[str, Any]:
        scope = CatalogScope(
            category=args.category,
            brand=args.brand,
            exclude_brands=tuple(args.exclude_brands),
            min_price=args.min_price,
            max_price=args.max_price,
            in_stock=args.in_stock_only,
        )
        target_price = args.target_price
        if target_price is None and args.sort == "relevance":
            target_price = args.max_price
        outcome = search.search_products(
            ctx.db, args.query, scope, sort=args.sort, for_air_travel=args.for_air_travel, recommended_use=args.recommended_use,
            target_price=target_price, left_handed=args.left_handed, index_factory=index_factory,
        )
        products = [
            {
                "product_id": hit.summary.product_id,
                "name": hit.summary.name,
                "brand": hit.summary.brand,
                "category": hit.summary.category,
                "current_price": hit.summary.current_price,
                "available": hit.summary.available,
                "stock_status": hit.summary.stock_status,
                "rating": hit.summary.rating,
                "recommended_for": hit.recommended_for,
                "not_recommended_for": hit.not_recommended_for,
            }
            for hit in outcome.hits
        ]
        ranking = ("semantic" if outcome.semantic else "keyword") if args.sort == "relevance" else args.sort
        if target_price is not None:
            ranking = "target_price"
        result: dict[str, Any] = {"products": products, "semantic": outcome.semantic, "ranking": ranking}
        if not products:
            result["message"] = "No encontré productos que coincidan con esa búsqueda y sus filtros. ¿Querías decir otro artículo o puedo ayudarte con otra búsqueda?"
        return result

    def _details(args: GetProductDetailsArgs, ctx: ToolContext) -> dict[str, Any]:
        detail = catalog.get_product_detail(ctx.db, args.product_id)
        return detail.model_dump(mode="json", exclude={"stock_by_warehouse", "related", "description"})

    return [
        ToolSpec(
            name="search_products",
            description=(
                "Busca productos del catálogo por necesidad o descripción y devuelve los 5 más adecuados con sus usos recomendados y no recomendados. "
                "Usala cuando el usuario describe qué quiere comprar o pide opciones. Pasá el presupuesto en max_price. "
                "ranking indica si se ordenó por similitud (semantic), palabras (keyword), precio o cercanía a target_price. "
                "No la uses para ver la ficha de un producto que ya conocés: para eso está get_product_details."
            ),
            args_model=SearchProductsArgs,
            handler=_search,
            model_fields=SEARCH_MODEL_FIELDS,
            read_only=True,
        ),
        ToolSpec(
            name="get_product_details",
            description=(
                "Devuelve la ficha de UN producto por su ID: especificaciones técnicas, características, garantía y usos. "
                "Usala cuando el usuario pregunta detalles de un producto que ya apareció en la conversación. "
                "No la uses para buscar productos nuevos."
            ),
            args_model=GetProductDetailsArgs,
            handler=_details,
            model_fields=DETAIL_MODEL_FIELDS,
            read_only=True,
        ),
    ]


TOOLS: list[ToolSpec] = make_catalog_tools()
