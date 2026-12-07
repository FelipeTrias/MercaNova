"""Precio y stock actuales y descuento de stock por depósito (recorrido Comprar, D-11 y D-13).

Fuente de verdad de precio y disponibilidad: tablas `prices` e `inventory` de SQLite (nunca Chroma ni el modelo).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import InventoryItem, Price, Product, Warehouse
from app.errors import ConflictError, NotFoundError
from app.schemas.catalog import WarehouseStockOut
from app.services.stock_rules import DATASET_STATUS_LABELS, LOW_STOCK_MAX, StockStatus, stock_status


class ProductUnavailableError(NotFoundError):
    """El producto no existe o no tiene precio cargado."""


class InsufficientStockError(ConflictError):
    """Se pidió más de lo disponible."""

    code = "INSUFFICIENT_STOCK"


@dataclass(frozen=True)
class ProductStock:
    """Foto del producto con su precio y disponible total en este momento."""

    product_id: str
    name: str
    image_url: str | None
    active: bool
    current_price_cents: int
    list_price_cents: int
    available: int | None  # None = no se pudo leer el stock (stock_verified = False)

    @property
    def stock_verified(self) -> bool:
        """True si el disponible se leyó de la base."""
        return self.available is not None

    @property
    def stock_status(self) -> StockStatus | None:
        """Estado de stock, o None si no se pudo verificar."""
        return None if self.available is None else stock_status(self.available)


# Disponible total (suma de depósitos) de varios productos en una sola consulta.
def available_by_product(db: Session, product_ids: Iterable[str]) -> dict[str, int]:
    """Devuelve {product_id: disponible}; los productos sin filas de inventario quedan en 0."""
    ids = list(dict.fromkeys(product_ids))
    if not ids:
        return {}
    rows = db.execute(
        select(InventoryItem.product_id, func.sum(InventoryItem.available_qty)).where(InventoryItem.product_id.in_(ids)).group_by(InventoryItem.product_id)
    ).all()
    found = {product_id: int(total or 0) for product_id, total in rows}
    return {product_id: found.get(product_id, 0) for product_id in ids}


# Lee producto y precio actuales; lanza 404 si no existe.
def _load_product_with_price(db: Session, product_id: str) -> tuple[Product, Price]:
    """Devuelve (Product, Price) o lanza ProductUnavailableError."""
    if not product_id.strip():
        raise ValueError("product_id no puede estar vacío.")
    row = db.execute(select(Product, Price).join(Price, Price.product_id == Product.product_id).where(Product.product_id == product_id)).first()
    if row is None:
        raise ProductUnavailableError(f"No existe el producto {product_id}. Revisá el ID en el catálogo.")
    return row[0], row[1]


# Precio y stock actuales de un producto (lo usan el carrito y la tool get_price_and_stock).
def get_product_stock(
    db: Session, product_id: str, *, tolerate_stock_error: bool = False, warehouse_id: str | None = None,
) -> ProductStock:
    """Devuelve la foto actual; con tolerate_stock_error, un fallo leyendo stock da available=None (fallback parcial)."""
    product, price = _load_product_with_price(db, product_id)
    try:
        if warehouse_id is None:
            available: int | None = available_by_product(db, [product_id])[product_id]
        else:
            quantity = db.scalar(select(InventoryItem.available_qty).where(
                InventoryItem.product_id == product_id, InventoryItem.warehouse_id == warehouse_id,
            ))
            available = 0 if quantity is None else quantity
    except SQLAlchemyError:
        if not tolerate_stock_error:
            raise
        available = None  # un SELECT fallido no invalida la sesión: el precio ya se leyó
    return ProductStock(
        product_id=product.product_id,
        name=product.name,
        image_url=product.image_url,
        active=product.active,
        current_price_cents=price.current_price_cents,
        list_price_cents=price.list_price_cents,
        available=available,
    )


# Lista los depósitos habilitados con unidades locales de este producto.
def pickup_locations(db: Session, product_id: str) -> list[WarehouseStockOut]:
    """Lee las opciones de retiro inmediato de SQLite."""
    if not product_id.strip():
        raise ValueError("product_id no puede estar vacío.")
    rows = db.execute(
        select(Warehouse, InventoryItem.available_qty)
        .join(InventoryItem, InventoryItem.warehouse_id == Warehouse.warehouse_id)
        .where(InventoryItem.product_id == product_id, InventoryItem.available_qty > 0, Warehouse.pickup_enabled.is_(True))
        .order_by(Warehouse.name, Warehouse.warehouse_id)
    )
    return [
        WarehouseStockOut(warehouse_id=w.warehouse_id, warehouse_name=w.name, available=available, pickup_enabled=w.pickup_enabled)
        for w, available in rows
    ]


# Orden de los depósitos para descontar (D-13): retiro → primero el elegido; después, los de más disponible.
def _allocation_order(rows: list[InventoryItem], preferred_warehouse_id: str | None) -> list[InventoryItem]:
    """Ordena las filas de inventario según la regla de reparto."""
    by_available = sorted(rows, key=lambda row: (-row.available_qty, row.warehouse_id))
    if preferred_warehouse_id is None:
        return by_available
    return sorted(by_available, key=lambda row: row.warehouse_id != preferred_warehouse_id)


# Descuenta `quantity` unidades repartidas entre depósitos con UPDATE condicional. No hace commit: corre dentro de la
# transacción de la orden, que hace rollback si algo falla.
def deduct_stock(db: Session, product_id: str, quantity: int, *, now: datetime, preferred_warehouse_id: str | None = None) -> dict[str, int]:
    """Baja on_hand_qty y available_qty juntos (D-13) y devuelve {warehouse_id: unidades descontadas}."""
    if quantity < 1:
        raise ValueError(f"La cantidad a descontar tiene que ser al menos 1 (se recibió {quantity}).")
    rows = list(db.scalars(select(InventoryItem).where(InventoryItem.product_id == product_id)))
    remaining = quantity
    taken: dict[str, int] = {}
    for row in _allocation_order(rows, preferred_warehouse_id):
        if remaining == 0:
            break
        take = min(remaining, row.available_qty)
        if take <= 0:
            continue
        _conditional_decrement(db, product_id, row.warehouse_id, take, now)
        taken[row.warehouse_id] = take
        remaining -= take
    if remaining > 0:
        available = quantity - remaining
        raise InsufficientStockError(
            f"Solo hay {available} unidades disponibles de {product_id}. Ajustá la cantidad en el carrito.",
            data={"product_id": product_id, "available": available, "requested": quantity},
        )
    db.expire_all()  # las filas cargadas quedaron viejas después de los UPDATE
    return taken


# UPDATE ... WHERE available_qty >= :qty: si otra compra se llevó el stock, no afecta filas y se aborta.
def _conditional_decrement(db: Session, product_id: str, warehouse_id: str, qty: int, now: datetime) -> None:
    """Descuenta qty de un depósito o lanza InsufficientStockError si ya no alcanza."""
    new_available = InventoryItem.available_qty - qty
    statement = (
        update(InventoryItem)
        .where(InventoryItem.product_id == product_id, InventoryItem.warehouse_id == warehouse_id, InventoryItem.available_qty >= qty)
        .values(
            on_hand_qty=InventoryItem.on_hand_qty - qty,
            available_qty=new_available,
            inventory_status=case(
                (new_available == 0, DATASET_STATUS_LABELS["out_of_stock"]),
                (new_available <= LOW_STOCK_MAX, DATASET_STATUS_LABELS["low_stock"]),
                else_=DATASET_STATUS_LABELS["in_stock"],
            ),
            inventory_updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if db.execute(statement).rowcount != 1:
        raise InsufficientStockError(
            f"El stock de {product_id} cambió mientras se confirmaba la compra. Revisá el resumen otra vez.",
            data={"product_id": product_id, "warehouse_id": warehouse_id},
        )
