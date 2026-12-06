"""Carrito por session_id (recorrido Comprar). El precio no se guarda: se lee de `prices` cada vez que se arma CartOut.

Reglas (en código, no en el prompt): cantidad 1–20 por línea, nunca más que el disponible, producto inactivo → 409.
Las usan igual la API y las tools del asistente (`add_to_cart`, `view_cart`).
"""

from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Cart, CartItem, Price, Product
from app.errors import ConflictError, DomainError, NotFoundError
from app.schemas.commerce import MAX_QUANTITY_PER_ITEM, CartItemOut, CartOut
from app.services.inventory import InsufficientStockError, ProductStock, available_by_product, get_product_stock
from app.services.stock_rules import from_cents, stock_status


class CartError(DomainError):
    """Regla del carrito violada (cantidad fuera de rango)."""

    code = "QUANTITY_LIMIT"


class CartItemNotFoundError(NotFoundError):
    """El producto no está en el carrito."""


class ProductInactiveError(ConflictError):
    """El producto está dado de baja y no se puede vender."""

    code = "PRODUCT_INACTIVE"


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# Valida el session_id y la cantidad antes de tocar la base.
def _validate(session_id: str, quantity: int | None = None) -> None:
    """Lanza ValueError o CartError si los argumentos no sirven."""
    if not session_id.strip():
        raise ValueError("session_id no puede estar vacío.")
    if quantity is not None and not 1 <= quantity <= MAX_QUANTITY_PER_ITEM:
        raise CartError(
            f"La cantidad por producto tiene que estar entre 1 y {MAX_QUANTITY_PER_ITEM}.",
            data={"max_quantity": MAX_QUANTITY_PER_ITEM},
        )


# Producto vendible con stock suficiente para `quantity` unidades en total.
def ensure_can_hold(stock: ProductStock, quantity: int) -> None:
    """Lanza ProductInactiveError o InsufficientStockError si la línea no puede tener esa cantidad."""
    if not stock.active:
        raise ProductInactiveError(
            f"{stock.name} no está disponible para la venta. Elegí otro producto.", data={"product_id": stock.product_id}
        )
    available = stock.available or 0
    if quantity > available:
        message = (
            f"{stock.name} no tiene stock en este momento."
            if available == 0
            else f"Solo hay {available} unidades disponibles de {stock.name}."
        )
        raise InsufficientStockError(message, data={"product_id": stock.product_id, "available": available, "requested": quantity})


# Devuelve el carrito (vacío si no existe) con precio y stock actuales.
def get_cart(db: Session, session_id: str) -> CartOut:
    """Arma CartOut leyendo precios y disponibles de la base."""
    _validate(session_id)
    rows = db.execute(
        select(CartItem, Product, Price)
        .join(Product, Product.product_id == CartItem.product_id)
        .join(Price, Price.product_id == CartItem.product_id)
        .where(CartItem.session_id == session_id)
        .order_by(CartItem.id)
    ).all()
    available = available_by_product(db, [item.product_id for item, _, _ in rows])
    items = [
        CartItemOut(
            product_id=product.product_id,
            name=product.name,
            image_url=product.image_url,
            unit_price=from_cents(price.current_price_cents),
            quantity=item.quantity,
            line_total=from_cents(price.current_price_cents * item.quantity),
            available=available[product.product_id],
            stock_status=stock_status(available[product.product_id]),
            active=product.active,
        )
        for item, product, price in rows
    ]
    total_cents = sum(price.current_price_cents * item.quantity for item, _, price in rows)
    return CartOut(session_id=session_id, items=items, total_items=sum(i.quantity for i in items), total=from_cents(total_cents))


def _find_item(db: Session, session_id: str, product_id: str) -> CartItem | None:
    return db.scalar(select(CartItem).where(CartItem.session_id == session_id, CartItem.product_id == product_id))


def _touch_cart(db: Session, session_id: str, now: datetime) -> None:
    """Crea el carrito si no existe y actualiza su fecha."""
    cart = db.get(Cart, session_id)
    if cart is None:
        db.add(Cart(session_id=session_id, created_at=now, updated_at=now))
        db.flush()
    else:
        cart.updated_at = now


# Suma `quantity` unidades del producto al carrito (lo crea si no estaba).
def add_item(db: Session, session_id: str, product_id: str, quantity: int = 1, *, retry: bool = False) -> CartOut:
    """Valida activo, tope por línea y stock sobre el total de la línea, y guarda."""
    _validate(session_id, quantity)
    stock = get_product_stock(db, product_id)
    item = _find_item(db, session_id, product_id)
    new_quantity = quantity + (item.quantity if item else 0)
    if new_quantity > MAX_QUANTITY_PER_ITEM:
        raise CartError(
            f"No se pueden tener más de {MAX_QUANTITY_PER_ITEM} unidades de {stock.name} (ya hay {new_quantity - quantity} en el carrito).",
            data={"max_quantity": MAX_QUANTITY_PER_ITEM, "in_cart": new_quantity - quantity},
        )
    ensure_can_hold(stock, new_quantity)
    now = _utcnow()
    try:
        _touch_cart(db, session_id, now)
        if item is None:
            db.add(CartItem(session_id=session_id, product_id=product_id, quantity=new_quantity, added_at=now))
        else:
            item.quantity = new_quantity
        db.commit()
    except IntegrityError:
        db.rollback()  # otro request creó la línea al mismo tiempo: se reintenta sumando a la existente
        if retry:
            raise
        return add_item(db, session_id, product_id, quantity, retry=True)
    except SQLAlchemyError:
        db.rollback()
        raise
    return get_cart(db, session_id)


# Fija la cantidad de una línea que ya está en el carrito.
def set_item_quantity(db: Session, session_id: str, product_id: str, quantity: int) -> CartOut:
    """Valida tope, activo y stock y reemplaza la cantidad."""
    _validate(session_id, quantity)
    item = _find_item(db, session_id, product_id)
    if item is None:
        raise CartItemNotFoundError(f"El producto {product_id} no está en el carrito.")
    ensure_can_hold(get_product_stock(db, product_id), quantity)
    item.quantity = quantity
    _touch_cart(db, session_id, _utcnow())
    db.commit()
    return get_cart(db, session_id)


# Saca una línea del carrito.
def remove_item(db: Session, session_id: str, product_id: str) -> CartOut:
    """Borra la línea o lanza 404 si no estaba."""
    _validate(session_id)
    item = _find_item(db, session_id, product_id)
    if item is None:
        raise CartItemNotFoundError(f"El producto {product_id} no está en el carrito.")
    db.delete(item)
    db.commit()
    return get_cart(db, session_id)


# Borra las líneas sin hacer commit (lo usa la orden dentro de su transacción).
def delete_items(db: Session, session_id: str) -> None:
    """Vacía el carrito dentro de la transacción en curso."""
    db.execute(delete(CartItem).where(CartItem.session_id == session_id))


# Vacía el carrito.
def clear_cart(db: Session, session_id: str) -> CartOut:
    """Borra todas las líneas y devuelve el carrito vacío."""
    _validate(session_id)
    delete_items(db, session_id)
    db.commit()
    return get_cart(db, session_id)
