"""Schemas de carrito, checkout y órdenes (recorrido Comprar). Contrato documentado en docs/API.md."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.schemas.common import Money, ProductId, SessionId, StrictModel
from app.services.stock_rules import StockStatus

# Tope por línea del carrito: evita pedidos absurdos y lo valida Pydantic antes del service.
MAX_QUANTITY_PER_ITEM = 20

Quantity = Annotated[int, Field(ge=1, le=MAX_QUANTITY_PER_ITEM)]

CONFIRMATION_MESSAGE = (
    "Al confirmar se registrará la orden, se descontará el stock de los productos y se vaciará el carrito. "
    "Es una compra ficticia: no se realiza ningún cobro."
)


# ---------- Carrito ----------


class AddCartItemRequest(StrictModel):
    """POST /api/cart/items: suma `quantity` unidades al producto (lo crea si no estaba)."""

    session_id: SessionId
    product_id: ProductId
    quantity: Quantity = 1


class UpdateCartItemRequest(StrictModel):
    """PATCH /api/cart/items/{product_id}: fija la cantidad de la línea."""

    session_id: SessionId
    quantity: Quantity


class CartItemOut(StrictModel):
    """Línea del carrito con precio y stock actuales."""

    product_id: ProductId
    name: str
    image_url: str | None = None
    unit_price: Money
    quantity: int = Field(ge=1)
    line_total: Money
    available: int = Field(ge=0)
    stock_status: StockStatus
    active: bool


class CartOut(StrictModel):
    """Carrito completo."""

    session_id: SessionId
    items: list[CartItemOut]
    total_items: int = Field(ge=0)
    total: Money
    currency: Literal["USD"] = "USD"


# ---------- Checkout ----------


class CheckoutPreviewRequest(StrictModel):
    """POST /api/checkout/preview."""

    session_id: SessionId


class CheckoutLineOut(StrictModel):
    """Línea del resumen de compra."""

    product_id: ProductId
    name: str
    quantity: int = Field(ge=1)
    unit_price: Money
    line_total: Money


class CheckoutPreviewOut(StrictModel):
    """Resumen validado que muestra el modal de confirmación."""

    confirmation_token: str = Field(description="ID de operación de corta vida; se manda en POST /api/orders.")
    expires_at: datetime
    lines: list[CheckoutLineOut]
    total: Money
    currency: Literal["USD"] = "USD"
    message: str = CONFIRMATION_MESSAGE


# ---------- Órdenes ----------


class CustomerIn(StrictModel):
    """Datos mínimos del comprador (compra ficticia, sin tarjeta)."""

    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ShippingFulfillment(StrictModel):
    """Envío a domicilio."""

    type: Literal["shipping"]
    address: str = Field(min_length=5, max_length=200)


class PickupFulfillment(StrictModel):
    """Retiro en un depósito con pickup habilitado."""

    type: Literal["pickup"]
    warehouse_id: str = Field(min_length=1)


Fulfillment = Annotated[ShippingFulfillment | PickupFulfillment, Field(discriminator="type")]


class CreateOrderRequest(StrictModel):
    """POST /api/orders: confirma la compra del preview identificado por el token."""

    session_id: SessionId
    confirmation_token: str = Field(min_length=1, max_length=64)
    customer: CustomerIn
    fulfillment: Fulfillment
    payment_method: Literal["fictitious"] = "fictitious"


class OrderItemOut(StrictModel):
    """Línea de la orden con el precio al momento de la compra."""

    product_id: ProductId
    name: str
    quantity: int = Field(ge=1)
    unit_price: Money
    line_total: Money


class OrderOut(StrictModel):
    """Orden completa (pantalla de confirmación y detalle del historial). No expone el email."""

    order_number: str = Field(pattern=r"^MN-ORD-\d{6}$")
    status: Literal["confirmed"]
    created_at: datetime
    customer_name: str
    fulfillment_type: Literal["shipping", "pickup"]
    shipping_address: str | None = None
    pickup_warehouse_id: str | None = None
    payment_method: Literal["fictitious"]
    items: list[OrderItemOut]
    total: Money
    currency: Literal["USD"] = "USD"


class OrderSummaryOut(StrictModel):
    """Orden en el historial."""

    order_number: str = Field(pattern=r"^MN-ORD-\d{6}$")
    status: Literal["confirmed"]
    created_at: datetime
    item_count: int = Field(ge=1)
    total: Money
    currency: Literal["USD"] = "USD"
