"""Tools del asistente. Un módulo por recorrido para no pisarse entre ramas:

- base.py           → contrato común (ToolSpec, ToolRegistry, ToolContext, ToolResult)
- catalog_tools.py  → Descubrir: search_products, get_product_details
- compare_tools.py  → Asistir: compare_products, get_related_products
- commerce_tools.py → Comprar: get_price_and_stock, add_to_cart, view_cart

Cada módulo expone `TOOLS: list[ToolSpec]`; `build_registry()` los junta. No existe tool para crear órdenes (D-12).
"""

from app.assistant.tools.base import ToolRegistry, ToolSpec


# Junta las tools de los tres recorridos en un registro. Cada recorrido agrega acá su import cuando lo tenga.
def build_registry(extra_tools: list[ToolSpec] | None = None) -> ToolRegistry:
    """Devuelve el registro con todas las tools del asistente."""
    registry = ToolRegistry()
    for spec in extra_tools or []:
        registry.register(spec)
    return registry
