"""Carga del catálogo validado a SQLite. Idempotente: si ya hay productos, no hace nada."""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Brand, Category, InventoryItem, Price, Product, ProductRelation, ProductSpec, Warehouse
from app.seed.loader import CatalogData, load_catalog
from app.services.stock_rules import to_cents

logger = logging.getLogger("mercanova.seed")


class SeedError(Exception):
    """Falló la carga del catálogo en la base."""


@dataclass(frozen=True)
class SeedResult:
    """Resultado de run_seed: si cargó o salteó, y cuántas filas insertó por tabla."""

    status: Literal["seeded", "skipped"]
    counts: dict[str, int] = field(default_factory=dict)


# Indica si la base ya tiene el catálogo cargado.
def is_seeded(session: Session) -> bool:
    """Devuelve True si existe al menos un producto."""
    return (session.scalar(select(func.count()).select_from(Product)) or 0) > 0


# Inserta todos los registros del catálogo en una sola transacción.
def seed_database(session: Session, data: CatalogData) -> dict[str, int]:
    """Carga marcas, categorías, depósitos, productos, specs, precios, inventario y relaciones."""
    rows: dict[str, list[object]] = {
        "brands": [Brand(brand_id=b.brand_id, name=b.brand_name, country_of_origin=b.country_of_origin, positioning=b.positioning) for b in data.brands],
        "categories": [
            Category(
                subcategory_id=c.subcategory_id,
                category_id=c.category_id,
                category_name=c.category_name,
                subcategory_name=c.subcategory_name,
                department=c.department,
                sort_order=c.sort_order,
            )
            for c in data.categories
        ],
        "warehouses": [
            Warehouse(
                warehouse_id=w.warehouse_id,
                name=w.warehouse_name,
                city=w.city,
                department=w.department,
                country=w.country,
                pickup_enabled=w.pickup_enabled,
                shipping_enabled=w.shipping_enabled,
            )
            for w in data.warehouses
        ],
        "products": [Product(**p.model_dump(exclude={"brand"})) for p in data.products],
        "product_specs": [ProductSpec(**s.model_dump()) for s in data.specs],
        "prices": [
            Price(
                product_id=p.product_id,
                currency=p.currency,
                list_price_cents=to_cents(p.list_price),
                current_price_cents=to_cents(p.current_price),
                discount_percent=p.discount_percent,
                tax_included=p.tax_included,
                price_updated_at=p.price_updated_at,
            )
            for p in data.prices
        ],
        "inventory": [InventoryItem(**i.model_dump()) for i in data.inventory],
        "product_relations": [ProductRelation(**r.model_dump()) for r in data.relations],
    }
    try:
        for table_rows in rows.values():
            session.add_all(table_rows)
            session.flush()
        session.commit()
    except SQLAlchemyError as error:
        session.rollback()
        raise SeedError(f"No se pudo cargar el catálogo en la base: {error}") from error
    return {table: len(table_rows) for table, table_rows in rows.items()}


# Carga el Excel en la base solo si está vacía (se llama al arrancar el backend).
def run_seed(session: Session, dataset_path: str | Path) -> SeedResult:
    """Ejecuta el seed de forma idempotente y devuelve qué hizo."""
    if is_seeded(session):
        logger.info("Catálogo ya cargado: se saltea el seed.")
        return SeedResult(status="skipped")
    data = load_catalog(dataset_path)
    counts = seed_database(session, data)
    logger.info("Catálogo cargado desde el Excel: %s", counts)
    return SeedResult(status="seeded", counts=counts)
