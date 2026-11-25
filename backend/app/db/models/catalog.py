"""Tablas del catálogo importadas del Excel de la cátedra (dueño: recorrido Descubrir).

Los precios se guardan en centavos enteros (D-16). El índice vectorial NO guarda precio ni stock (D-06):
la fuente de verdad de precio y disponibilidad son las tablas `prices` e `inventory`.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Brand(Base):
    """Marca (hoja Brands)."""

    __tablename__ = "brands"

    brand_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    country_of_origin: Mapped[str] = mapped_column(String(100))
    positioning: Mapped[str] = mapped_column(String(50))


class Category(Base):
    """Subcategoría con su categoría padre (hoja Categories: una fila por subcategoría)."""

    __tablename__ = "categories"

    subcategory_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    category_id: Mapped[str] = mapped_column(String(16), index=True)
    category_name: Mapped[str] = mapped_column(String(100), index=True)
    subcategory_name: Mapped[str] = mapped_column(String(100))
    department: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer)


class Warehouse(Base):
    """Depósito (hoja Warehouses)."""

    __tablename__ = "warehouses"

    warehouse_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    city: Mapped[str] = mapped_column(String(100))
    department: Mapped[str] = mapped_column(String(100))
    country: Mapped[str] = mapped_column(String(100))
    pickup_enabled: Mapped[bool] = mapped_column(Boolean)
    shipping_enabled: Mapped[bool] = mapped_column(Boolean)


class Product(Base):
    """Ficha de producto (hoja Products). Los campos de lista se guardan con el separador "; " del Excel."""

    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    sku: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    brand_id: Mapped[str] = mapped_column(ForeignKey("brands.brand_id"), index=True)
    category: Mapped[str] = mapped_column(String(100), index=True)
    subcategory: Mapped[str] = mapped_column(String(100))
    short_description: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    recommended_for: Mapped[str | None] = mapped_column(Text)
    not_recommended_for: Mapped[str | None] = mapped_column(Text)
    key_features: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(String(50))
    weight_kg: Mapped[float | None] = mapped_column(Float)
    width_cm: Mapped[float | None] = mapped_column(Float)
    height_cm: Mapped[float | None] = mapped_column(Float)
    depth_cm: Mapped[float | None] = mapped_column(Float)
    warranty_months: Mapped[int] = mapped_column(Integer)
    return_days: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)
    review_count: Mapped[int] = mapped_column(Integer)
    launch_date: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, index=True)
    image_url: Mapped[str | None] = mapped_column(String(300))

    brand: Mapped[Brand] = relationship()
    price: Mapped["Price"] = relationship(back_populates="product", uselist=False)
    inventory: Mapped[list["InventoryItem"]] = relationship(back_populates="product")
    specs: Mapped[list["ProductSpec"]] = relationship(back_populates="product", order_by="ProductSpec.id")


class ProductSpec(Base):
    """Especificación clave-valor (hoja Specifications)."""

    __tablename__ = "product_specs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"), index=True)
    attribute_group: Mapped[str] = mapped_column(String(100))
    attribute_name: Mapped[str] = mapped_column(String(100))
    value_text: Mapped[str | None] = mapped_column(String(200))
    value_number: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20))

    product: Mapped[Product] = relationship(back_populates="specs")


class Price(Base):
    """Precio actual en centavos (hoja Pricing)."""

    __tablename__ = "prices"
    __table_args__ = (
        CheckConstraint("list_price_cents > 0", name="ck_prices_list_positive"),
        CheckConstraint("current_price_cents > 0", name="ck_prices_current_positive"),
    )

    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3))
    list_price_cents: Mapped[int] = mapped_column(Integer)
    current_price_cents: Mapped[int] = mapped_column(Integer)
    discount_percent: Mapped[int] = mapped_column(Integer)
    tax_included: Mapped[bool] = mapped_column(Boolean)
    price_updated_at: Mapped[datetime] = mapped_column(DateTime)

    product: Mapped[Product] = relationship(back_populates="price")


class InventoryItem(Base):
    """Stock de un producto en un depósito (hoja Inventory).

    Invariante del dataset que la app mantiene (D-13): available_qty = on_hand_qty - reserved_qty.
    """

    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("on_hand_qty >= 0", name="ck_inventory_on_hand_non_negative"),
        CheckConstraint("reserved_qty >= 0", name="ck_inventory_reserved_non_negative"),
        CheckConstraint("available_qty >= 0", name="ck_inventory_available_non_negative"),
        CheckConstraint("available_qty = on_hand_qty - reserved_qty", name="ck_inventory_available_invariant"),
    )

    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"), primary_key=True)
    warehouse_id: Mapped[str] = mapped_column(ForeignKey("warehouses.warehouse_id"), primary_key=True)
    on_hand_qty: Mapped[int] = mapped_column(Integer)
    reserved_qty: Mapped[int] = mapped_column(Integer)
    available_qty: Mapped[int] = mapped_column(Integer)
    inventory_status: Mapped[str] = mapped_column(String(20))
    inventory_updated_at: Mapped[datetime] = mapped_column(DateTime)

    product: Mapped[Product] = relationship(back_populates="inventory")
    warehouse: Mapped[Warehouse] = relationship()


class ProductRelation(Base):
    """Relación entre productos (hoja Relations): alternative_to, accessory_for, often_bought_with."""

    __tablename__ = "product_relations"
    __table_args__ = (UniqueConstraint("product_id", "related_product_id", "relation_type", name="uq_product_relation"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"), index=True)
    related_product_id: Mapped[str] = mapped_column(ForeignKey("products.product_id"))
    relation_type: Mapped[str] = mapped_column(String(30))
    strength: Mapped[float] = mapped_column(Float)
