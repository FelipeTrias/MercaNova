"""Endpoints de carrito, checkout y órdenes (recorrido Comprar). Solo validan la entrada y llaman a services."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commerce import (
    AddCartItemRequest,
    CartOut,
    CheckoutPreviewOut,
    CheckoutPreviewRequest,
    CreateOrderRequest,
    OrderOut,
    OrderSummaryOut,
    UpdateCartItemRequest,
)
from app.schemas.common import ErrorResponse, ProductId, SessionId
from app.services import cart, checkout, orders

router = APIRouter(tags=["comprar"])

DbSession = Annotated[Session, Depends(get_db)]
SessionQuery = Annotated[SessionId, Query()]
ProductPath = Annotated[ProductId, Path()]
ORDER_NUMBER_PATTERN = r"^MN-ORD-\d{6}$"
ERRORS = {code: {"model": ErrorResponse} for code in (400, 404, 409, 410, 422)}


# ---------- Carrito ----------


@router.get("/cart", response_model=CartOut, responses=ERRORS)
def get_cart(db: DbSession, session_id: SessionQuery) -> CartOut:
    """Carrito de la sesión (vacío si no existe)."""
    return cart.get_cart(db, session_id)


@router.post("/cart/items", response_model=CartOut, responses=ERRORS)
def add_cart_item(db: DbSession, body: AddCartItemRequest) -> CartOut:
    """Suma unidades de un producto al carrito."""
    return cart.add_item(db, body.session_id, body.product_id, body.quantity)


@router.patch("/cart/items/{product_id}", response_model=CartOut, responses=ERRORS)
def update_cart_item(db: DbSession, product_id: ProductPath, body: UpdateCartItemRequest) -> CartOut:
    """Fija la cantidad de una línea."""
    return cart.set_item_quantity(db, body.session_id, product_id, body.quantity)


@router.delete("/cart/items/{product_id}", response_model=CartOut, responses=ERRORS)
def remove_cart_item(db: DbSession, product_id: ProductPath, session_id: SessionQuery) -> CartOut:
    """Saca una línea del carrito."""
    return cart.remove_item(db, session_id, product_id)


@router.delete("/cart", response_model=CartOut, responses=ERRORS)
def clear_cart(db: DbSession, session_id: SessionQuery) -> CartOut:
    """Vacía el carrito."""
    return cart.clear_cart(db, session_id)


# ---------- Checkout y órdenes ----------


@router.post("/checkout/preview", response_model=CheckoutPreviewOut, responses=ERRORS)
def checkout_preview(db: DbSession, body: CheckoutPreviewRequest) -> CheckoutPreviewOut:
    """Valida el carrito y devuelve el resumen con confirmation_token."""
    return checkout.create_preview(db, body.session_id)


@router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED, responses={200: {"model": OrderOut}, **ERRORS})
def create_order(db: DbSession, body: CreateOrderRequest, response: Response) -> OrderOut:
    """Confirma la compra: 201 la primera vez, 200 si el token ya se había usado (misma orden)."""
    result = orders.create_order(db, body)
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return result.order


@router.get("/orders", response_model=list[OrderSummaryOut], responses=ERRORS)
def list_orders(db: DbSession, session_id: SessionQuery) -> list[OrderSummaryOut]:
    """Historial de la sesión, más recientes primero."""
    return orders.list_orders(db, session_id)


@router.get("/orders/{order_number}", response_model=OrderOut, responses=ERRORS)
def get_order(db: DbSession, order_number: Annotated[str, Path(pattern=ORDER_NUMBER_PATTERN)], session_id: SessionQuery) -> OrderOut:
    """Detalle de una orden de la sesión (sin email)."""
    return orders.get_order(db, session_id, order_number)
