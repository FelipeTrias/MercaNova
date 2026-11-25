"""Fábricas chicas de datos para tests (en vez de cargar el Excel entero)."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import Brand, InventoryItem, Price, Product, Warehouse
from app.services.stock_rules import DATASET_STATUS_LABELS, stock_status, to_cents

NOW = datetime(2026, 11, 25, 12, 0, 0)


# Crea la marca si no existe.
def make_brand(db: Session, brand_id: str = "BR-TST", name: str = "TestBrand") -> Brand:
    """Devuelve una marca de prueba."""
    brand = db.get(Brand, brand_id)
    if brand is None:
        brand = Brand(brand_id=brand_id, name=name, country_of_origin="Uruguay", positioning="balanced")
        db.add(brand)
        db.flush()
    return brand


# Crea el depósito si no existe.
def make_warehouse(db: Session, warehouse_id: str = "WH-1", pickup_enabled: bool = True) -> Warehouse:
    """Devuelve un depósito de prueba."""
    warehouse = db.get(Warehouse, warehouse_id)
    if warehouse is None:
        warehouse = Warehouse(
            warehouse_id=warehouse_id,
            name=f"Depósito {warehouse_id}",
            city="Montevideo",
            department="Montevideo",
            country="Uruguay",
            pickup_enabled=pickup_enabled,
            shipping_enabled=True,
        )
        db.add(warehouse)
        db.flush()
    return warehouse


# Crea un producto con precio y stock por depósito: make_product(db, price=100, stock={"WH-1": 3}).
def make_product(
    db: Session,
    product_id: str = "MN-TST-0001",
    *,
    name: str = "Test Product",
    category: str = "Headphones",
    price: float = 100.0,
    list_price: float | None = None,
    stock: dict[str, int] | None = None,
    reserved: dict[str, int] | None = None,
    active: bool = True,
    brand_id: str = "BR-TST",
) -> Product:
    """Inserta y devuelve un producto completo listo para usar en services y tools."""
    make_brand(db, brand_id)
    product = Product(
        product_id=product_id,
        sku=f"SKU-{product_id}",
        name=name,
        brand_id=brand_id,
        category=category,
        subcategory="General",
        short_description=f"{name} short description.",
        description=f"{name} long description.",
        recommended_for="office work; video calls",
        not_recommended_for=None,
        key_features="feature one; feature two",
        tags="test",
        color="Black",
        warranty_months=12,
        return_days=30,
        rating=4.5,
        review_count=10,
        active=active,
        image_url=None,
    )
    db.add(product)
    db.add(
        Price(
            product_id=product_id,
            currency="USD",
            list_price_cents=to_cents(list_price if list_price is not None else price),
            current_price_cents=to_cents(price),
            discount_percent=0,
            tax_included=True,
            price_updated_at=NOW,
        )
    )
    for warehouse_id, available in (stock if stock is not None else {"WH-1": 5}).items():
        make_warehouse(db, warehouse_id)
        held = (reserved or {}).get(warehouse_id, 0)
        db.add(
            InventoryItem(
                product_id=product_id,
                warehouse_id=warehouse_id,
                on_hand_qty=available + held,
                reserved_qty=held,
                available_qty=available,
                inventory_status=DATASET_STATUS_LABELS[stock_status(available)],
                inventory_updated_at=NOW,
            )
        )
    db.flush()
    return product
