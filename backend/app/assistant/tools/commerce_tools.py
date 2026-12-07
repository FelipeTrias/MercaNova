"""Tools de compra del asistente (recorrido Comprar): `get_price_and_stock`, `add_to_cart` y `view_cart`.

Mínimo privilegio (D-12): del carrito el modelo solo puede agregar y ver; cambiar cantidades, quitar y confirmar la
compra se hace en la UI. No existe tool para crear órdenes. Las reglas (activo, stock, tope por línea) están en
`services/cart.py`; los errores de negocio vuelven al modelo como tool result (D-19).
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from app.assistant.tools.base import ToolContext, ToolSpec
from app.errors import NotFoundError
from app.schemas.commerce import MAX_QUANTITY_PER_ITEM, CartOut
from app.services import cart, catalog, inventory
from app.services.stock_rules import from_cents

PRODUCT_ID_PATTERN = r"^MN-[A-Z]{3}-\d{4}$"

# Campos que ve el modelo (contexto mínimo, D-22).
PRICE_STOCK_MODEL_FIELDS = frozenset(
    {"product_id", "name", "active", "current_price", "list_price", "available", "stock_status", "stock_verified", "message"}
)
CART_MODEL_FIELDS = frozenset(
    {"added", "cart", "items", "product_id", "name", "quantity", "quantity_in_cart", "unit_price", "line_total", "total_items", "total", "message"}
)

STOCK_NOT_VERIFIED_MESSAGE = "No se pudo verificar el stock. Decile al usuario el precio y que no pudiste confirmar la disponibilidad."
INACTIVE_MESSAGE = "Este producto no está a la venta: no lo recomiendes ni lo agregues al carrito."


class ProductIdArgs(BaseModel):
    """Argumentos de get_price_and_stock."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: str = Field(min_length=1, pattern=PRODUCT_ID_PATTERN, description="ID del producto tal como vino en una tool (ej. MN-HEA-0003).")

    # Parámetro interno; el modelo sigue viendo la tool de stock total.
    warehouse_id: SkipJsonSchema[str | None] = Field(default=None, min_length=1, max_length=40)
    include_pickup_locations: SkipJsonSchema[bool] = False


class AddToCartArgs(BaseModel):
    """Argumentos de add_to_cart."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: str = Field(min_length=1, pattern=PRODUCT_ID_PATTERN, description="ID del producto tal como vino en una tool (ej. MN-HEA-0003).")
    quantity: int = Field(default=1, ge=1, le=MAX_QUANTITY_PER_ITEM, description="Unidades a sumar. 1 si el usuario no dijo cuántas.")


class ViewCartArgs(BaseModel):
    """view_cart no recibe argumentos: el carrito es el de la sesión del chat."""

    model_config = ConfigDict(extra="forbid")


# Precio y stock actuales con fallback parcial: si el stock no se pudo leer, devuelve el precio con stock_verified=false.
def _price_and_stock(args: ProductIdArgs, ctx: ToolContext) -> dict[str, Any]:
    if args.warehouse_id is not None and not any(w.warehouse_id == args.warehouse_id for w in catalog.list_warehouses(ctx.db)):
        raise NotFoundError("No existe ese depósito. Verificá su ID antes de consultar stock.")
    stock = inventory.get_product_stock(ctx.db, args.product_id, tolerate_stock_error=True, warehouse_id=args.warehouse_id)
    result: dict[str, Any] = {
        "product_id": stock.product_id,
        "name": stock.name,
        "active": stock.active,
        "current_price": from_cents(stock.current_price_cents),
        "list_price": from_cents(stock.list_price_cents),
        "available": stock.available,
        "stock_status": stock.stock_status,
        "stock_verified": stock.stock_verified,
    }
    if args.warehouse_id is not None:
        result["warehouse_available"] = result.pop("available")
        result.pop("stock_status")
    elif args.include_pickup_locations and stock.stock_verified and stock.active:
        result["pickup_locations"] = [location.model_dump() for location in inventory.pickup_locations(ctx.db, args.product_id)]
    if not stock.stock_verified:
        result["message"] = STOCK_NOT_VERIFIED_MESSAGE
    elif not stock.active:
        result["message"] = INACTIVE_MESSAGE
    return result


# Resumen del carrito para el modelo (sin imágenes ni campos que no usa).
def _cart_summary(cart_out: CartOut) -> dict[str, Any]:
    return {
        "items": [
            {"product_id": i.product_id, "name": i.name, "quantity": i.quantity, "unit_price": i.unit_price, "line_total": i.line_total}
            for i in cart_out.items
        ],
        "total_items": cart_out.total_items,
        "total": cart_out.total,
    }


def _add_to_cart(args: AddToCartArgs, ctx: ToolContext) -> dict[str, Any]:
    cart_out = cart.add_item(ctx.db, ctx.session_id, args.product_id, args.quantity)
    line = next(item for item in cart_out.items if item.product_id == args.product_id)
    return {
        "added": {"product_id": line.product_id, "name": line.name, "quantity": args.quantity, "quantity_in_cart": line.quantity},
        "cart": _cart_summary(cart_out),
        "message": "Agregado. Para comprar, el usuario confirma desde el carrito (vos no podés confirmar la compra).",
    }


def _view_cart(_args: ViewCartArgs, ctx: ToolContext) -> dict[str, Any]:
    summary = _cart_summary(cart.get_cart(ctx.db, ctx.session_id))
    if not summary["items"]:
        summary["message"] = "El carrito está vacío."
    return {"cart": summary}


TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="get_price_and_stock",
        description=(
            "Devuelve el precio actual, el precio de lista y las unidades disponibles de UN producto, leídos de la base en este momento. "
            "Usala siempre antes de decir un precio o si hay stock. No la uses para buscar productos: para eso está search_products."
        ),
        args_model=ProductIdArgs,
        handler=_price_and_stock,
        model_fields=PRICE_STOCK_MODEL_FIELDS,
        read_only=True,
    ),
    ToolSpec(
        name="add_to_cart",
        description=(
            "Agrega unidades de un producto al carrito del usuario, validando que esté a la venta y que haya stock. "
            "Usala solo cuando el usuario pide agregar un producto concreto. No confirma la compra: eso lo hace el usuario en el checkout."
        ),
        args_model=AddToCartArgs,
        handler=_add_to_cart,
        model_fields=CART_MODEL_FIELDS,
        read_only=False,
    ),
    ToolSpec(
        name="view_cart",
        description=(
            "Muestra el carrito actual del usuario con cantidades, precios actuales y total. "
            "Usala cuando el usuario pregunta qué tiene en el carrito o cuánto suma. No sirve para modificarlo."
        ),
        args_model=ViewCartArgs,
        handler=_view_cart,
        model_fields=CART_MODEL_FIELDS,
        read_only=True,
    ),
]
