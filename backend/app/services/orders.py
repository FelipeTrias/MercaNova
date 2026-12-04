"""Confirmación de la compra e historial de órdenes (recorrido Comprar, RF-12 a RF-16).

`create_order` corre en UNA transacción: reclama el token, revalida contra el preview, descuenta stock (D-13), crea la
orden y vacía el carrito. Ante cualquier error, rollback completo. Mismo token → misma orden (idempotencia).
Solo se llega acá desde la UI después del modal de confirmación: el asistente no tiene tool para crear órdenes (D-12).
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import CheckoutPreview, Order, OrderItem, Warehouse
from app.errors import ConflictError, DomainError, NotFoundError
from app.schemas.commerce import CreateOrderRequest, OrderItemOut, OrderOut, OrderSummaryOut, PickupFulfillment, ShippingFulfillment
from app.services import cart, checkout, inventory
from app.services.stock_rules import from_cents

ORDER_STATUS = "confirmed"
ORDER_CURRENCY = "USD"


class OrderError(DomainError):
    """La orden no se puede crear con esos datos (por ejemplo, depósito sin retiro)."""

    code = "DOMAIN_ERROR"


class OrderNotFoundError(NotFoundError):
    """La orden o el token no existen para esta sesión."""


class PreviewExpiredError(DomainError):
    """El token de confirmación venció."""

    status_code = 410
    code = "PREVIEW_EXPIRED"


class PreviewOutdatedError(ConflictError):
    """Cambió el precio, el stock o el carrito desde el preview."""

    code = "PREVIEW_OUTDATED"


@dataclass(frozen=True)
class OrderResult:
    """Orden y si se creó ahora (201) o ya existía para ese token (200)."""

    order: OrderOut
    created: bool


# Confirma la compra del preview identificado por el token.
def create_order(db: Session, request: CreateOrderRequest, *, now: datetime | None = None) -> OrderResult:
    """Crea la orden en una transacción o devuelve la ya creada con ese token."""
    current_time = now or checkout.utcnow()
    preview = db.get(CheckoutPreview, request.confirmation_token)
    if preview is None or preview.session_id != request.session_id:
        raise OrderNotFoundError("No encontramos esa confirmación. Volvé a revisar el resumen de compra.")
    if preview.used_at is not None:
        return OrderResult(order=_existing_order(db, preview.token), created=False)
    if current_time >= preview.expires_at:
        raise PreviewExpiredError("La confirmación venció. Revisá el resumen de compra otra vez y confirmá de nuevo.")
    warehouse_id = _pickup_warehouse(db, request)
    try:
        lines = _revalidate(db, preview)  # sin escrituras todavía: si cambió algo, se crea un preview nuevo
    except DomainError:
        already = _already_confirmed(db, preview.token)  # doble clic: el otro request pudo confirmar mientras revalidábamos
        if already is None:
            raise
        return OrderResult(order=already, created=False)
    try:
        if not _claim_token(db, preview.token, current_time):
            db.rollback()  # otro request (doble clic) ya confirmó este token
            return OrderResult(order=_existing_order(db, preview.token), created=False)
        for line in lines:
            inventory.deduct_stock(db, line.product_id, line.quantity, now=current_time, preferred_warehouse_id=warehouse_id)
        order = _insert_order(db, request, preview, lines, warehouse_id, current_time)
        cart.delete_items(db, request.session_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return OrderResult(order=to_order_out(order), created=True)


# Si otro request confirmó este token mientras tanto, devuelve su orden (ve datos frescos); si no, None.
def _already_confirmed(db: Session, token: str) -> OrderOut | None:
    """Orden ya creada con el token, o None si sigue sin usarse."""
    db.rollback()  # cierra la lectura vieja para ver lo que el otro request confirmó
    order = db.scalar(select(Order).where(Order.confirmation_token == token))
    return None if order is None else to_order_out(order)


# Valida el retiro en depósito antes de escribir nada.
def _pickup_warehouse(db: Session, request: CreateOrderRequest) -> str | None:
    """Devuelve el warehouse_id del retiro, None si es envío, o lanza si el depósito no sirve."""
    if not isinstance(request.fulfillment, PickupFulfillment):
        return None
    warehouse = db.get(Warehouse, request.fulfillment.warehouse_id)
    if warehouse is None:
        raise OrderNotFoundError(f"No existe el depósito {request.fulfillment.warehouse_id}. Elegí uno de la lista.")
    if not warehouse.pickup_enabled:
        raise OrderError(f"El depósito {warehouse.name} no tiene retiro habilitado. Elegí otro o pedí envío.")
    return warehouse.warehouse_id


# Compara el carrito actual con la foto del preview. Si algo cambió, devuelve un preview nuevo en el error.
def _revalidate(db: Session, preview: CheckoutPreview) -> list[checkout.CheckoutLine]:
    """Devuelve las líneas a comprar o lanza PREVIEW_OUTDATED / INSUFFICIENT_STOCK / EMPTY_CART."""
    lines = checkout.current_lines(db, preview.session_id)
    if lines != checkout.snapshot_lines(preview):
        new_preview = checkout.create_preview(db, preview.session_id)
        raise PreviewOutdatedError(
            "El precio, el stock o el carrito cambiaron desde el resumen. Revisá el resumen nuevo y confirmá otra vez.",
            data={"preview": new_preview.model_dump(mode="json")},
        )
    return lines


# Marca el token como usado con un UPDATE condicional: solo un request puede reclamarlo.
def _claim_token(db: Session, token: str, now: datetime) -> bool:
    """True si este request se quedó con el token."""
    statement = (
        update(CheckoutPreview)
        .where(CheckoutPreview.token == token, CheckoutPreview.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    return db.execute(statement).rowcount == 1


# Inserta la orden con sus líneas. order_number = MN-ORD- + el siguiente id con 6 dígitos.
def _insert_order(
    db: Session, request: CreateOrderRequest, preview: CheckoutPreview, lines: list[checkout.CheckoutLine], warehouse_id: str | None, now: datetime
) -> Order:
    """Crea Order y OrderItem dentro de la transacción en curso."""
    next_id = (db.scalar(select(func.max(Order.id))) or 0) + 1
    order = Order(
        order_number=f"MN-ORD-{next_id:06d}",
        confirmation_token=preview.token,
        session_id=request.session_id,
        status=ORDER_STATUS,
        customer_name=request.customer.name,
        customer_email=request.customer.email,
        fulfillment_type=request.fulfillment.type,
        shipping_address=request.fulfillment.address if isinstance(request.fulfillment, ShippingFulfillment) else None,
        pickup_warehouse_id=warehouse_id,
        payment_method=request.payment_method,
        currency=ORDER_CURRENCY,
        total_cents=sum(line.line_total_cents for line in lines),
        created_at=now,
        items=[
            OrderItem(
                product_id=line.product_id,
                product_name=line.name,
                quantity=line.quantity,
                unit_price_cents=line.unit_price_cents,
                line_total_cents=line.line_total_cents,
            )
            for line in lines
        ],
    )
    db.add(order)
    db.flush()
    return order


def _existing_order(db: Session, token: str) -> OrderOut:
    """Orden ya creada con ese token."""
    order = db.scalar(select(Order).where(Order.confirmation_token == token))
    if order is None:
        raise OrderNotFoundError("La confirmación ya se usó pero no encontramos la orden. Revisá tu historial de órdenes.")
    return to_order_out(order)


# Convierte la fila en OrderOut. Nunca expone el email.
def to_order_out(order: Order) -> OrderOut:
    """Orden completa para la confirmación y el detalle."""
    return OrderOut(
        order_number=order.order_number,
        status=ORDER_STATUS,
        created_at=order.created_at.replace(tzinfo=UTC),
        customer_name=order.customer_name,
        fulfillment_type=order.fulfillment_type,  # type: ignore[arg-type]
        shipping_address=order.shipping_address,
        pickup_warehouse_id=order.pickup_warehouse_id,
        payment_method="fictitious",
        items=[
            OrderItemOut(
                product_id=item.product_id,
                name=item.product_name,
                quantity=item.quantity,
                unit_price=from_cents(item.unit_price_cents),
                line_total=from_cents(item.line_total_cents),
            )
            for item in order.items
        ],
        total=from_cents(order.total_cents),
    )


# Historial de la sesión, más recientes primero.
def list_orders(db: Session, session_id: str) -> list[OrderSummaryOut]:
    """Resumen de cada orden de la sesión."""
    if not session_id.strip():
        raise ValueError("session_id no puede estar vacío.")
    orders = db.scalars(select(Order).where(Order.session_id == session_id).order_by(Order.created_at.desc(), Order.id.desc()))
    return [
        OrderSummaryOut(
            order_number=order.order_number,
            status=ORDER_STATUS,
            created_at=order.created_at.replace(tzinfo=UTC),
            item_count=sum(item.quantity for item in order.items),
            total=from_cents(order.total_cents),
        )
        for order in orders
    ]


# Detalle de una orden de la sesión; 404 si no existe o es de otra sesión.
def get_order(db: Session, session_id: str, order_number: str) -> OrderOut:
    """Devuelve la orden si pertenece a la sesión."""
    order = db.scalar(select(Order).where(Order.order_number == order_number, Order.session_id == session_id))
    if order is None:
        raise OrderNotFoundError(f"No encontramos la orden {order_number}.")
    return to_order_out(order)
