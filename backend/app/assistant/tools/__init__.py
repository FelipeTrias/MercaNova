"""Tools del asistente. Un módulo por recorrido para no pisarse entre ramas:

- base.py           → contrato común (ToolSpec, ToolRegistry, ToolContext, ToolResult)
- catalog_tools.py  → Descubrir: search_products, get_product_details
- compare_tools.py  → Asistir: compare_products, get_related_products
- commerce_tools.py → Comprar: get_price_and_stock, add_to_cart, view_cart

Cada módulo expone `TOOLS: list[ToolSpec]`; `build_registry()` los junta. No existe tool para crear órdenes (D-12).
"""

from app.assistant.tools.base import ToolRegistry, ToolSpec
from app.assistant.tools.catalog_tools import TOOLS as CATALOG_TOOLS
from app.assistant.tools.commerce_tools import TOOLS as COMMERCE_TOOLS
from app.assistant.tools.compare_tools import TOOLS as COMPARE_TOOLS


# Tools reales de la app. Cada recorrido suma acá su lista cuando la tenga.
def default_tools() -> list[ToolSpec]:
    """Devuelve las tools reales de todos los recorridos implementados."""
    return [*CATALOG_TOOLS, *COMPARE_TOOLS, *COMMERCE_TOOLS]


# Arma el registro: sin argumentos, con las tools reales; con una lista (tests, evals), exactamente esas.
def build_registry(extra_tools: list[ToolSpec] | None = None) -> ToolRegistry:
    """Devuelve el registro con las tools del asistente."""
    registry = ToolRegistry()
    for spec in default_tools() if extra_tools is None else extra_tools:
        registry.register(spec)
    return registry
