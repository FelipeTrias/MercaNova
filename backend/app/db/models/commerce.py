"""Tablas operativas de compra: carrito, preview de checkout y órdenes (dueño: recorrido Comprar).

No vienen en el dataset: las diseñó el equipo (ver docs/MODELO_DATOS.md). Montos en centavos (D-16).
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Cart(Base):
    """Carrito de una sesión anónima (session_id generado por el frontend)."""

    __tablename__ = "carts"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)

    items: Mapped[list["CartItem"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan", order_by="CartItem.id"
    )


class CartItem(Base):
    """Línea del carrito. El precio NO se guarda acá: se lee siempre de `prices` al mostrar o confirmar."""

    __tablename__ = "cart_items"
    __table_args__ = (
        UniqueConstraint("session_id", "product_id", name="uq_cart_item_product"),
        CheckConstraint("quantity > 0", name="ck_cart_item_quantity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("carts.session_id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"))
    quantity: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(DateTime)

    cart: Mapped[Cart] = relationship(back_populates="items")


class CheckoutPreview(Base):
    """Resumen validado del carrito con un token de corta vida.

    El token es también el ID de operación: confirmar dos veces el mismo token devuelve la misma orden.
    `lines_json` guarda la foto de [{product_id, quantity, unit_price_cents}] para detectar cambios de precio o stock.
    """

    __tablename__ = "checkout_previews"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    lines_json: Mapped[str] = mapped_column(Text)
    total_cents: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)


class Order(Base):
    """Orden confirmada. `order_number` es el ID legible (MN-ORD-000123)."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("fulfillment_type IN ('shipping', 'pickup')", name="ck_order_fulfillment_type"),
        CheckConstraint("total_cents > 0", name="ck_order_total_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_number: Mapped[str] = mapped_column(String(20), unique=True)
    confirmation_token: Mapped[str] = mapped_column(ForeignKey("checkout_previews.token"), unique=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))
    customer_name: Mapped[str] = mapped_column(String(100))
    customer_email: Mapped[str] = mapped_column(String(200))
    fulfillment_type: Mapped[str] = mapped_column(String(10))
    shipping_address: Mapped[str | None] = mapped_column(String(200))
    pickup_warehouse_id: Mapped[str | None] = mapped_column(ForeignKey("warehouses.warehouse_id"))
    payment_method: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    total_cents: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItem.id"
    )


class OrderItem(Base):
    """Línea de la orden con el precio y el nombre al momento de la compra."""

    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_order_item_quantity_positive"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"))
    product_name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_cents: Mapped[int] = mapped_column(Integer)
    line_total_cents: Mapped[int] = mapped_column(Integer)

    order: Mapped[Order] = relationship(back_populates="items")
