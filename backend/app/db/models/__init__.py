"""Modelos SQLAlchemy, separados por recorrido para evitar conflictos entre ramas.

- catalog.py  → Descubrir (datos del Excel)
- commerce.py → Comprar (carrito, checkout, órdenes)
- chat.py     → Asistir (historial del chat)

Importar este paquete registra todas las tablas en Base.metadata.
"""

from app.db.models.catalog import Brand, Category, InventoryItem, Price, Product, ProductRelation, ProductSpec, Warehouse
from app.db.models.chat import ChatMessage
from app.db.models.commerce import Cart, CartItem, CheckoutPreview, Order, OrderItem

__all__ = [
    "Brand",
    "Cart",
    "CartItem",
    "Category",
    "ChatMessage",
    "CheckoutPreview",
    "InventoryItem",
    "Order",
    "OrderItem",
    "Price",
    "Product",
    "ProductRelation",
    "ProductSpec",
    "Warehouse",
]
