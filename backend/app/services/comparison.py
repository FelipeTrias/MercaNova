"""Tabla comparativa del chat (recorrido Asistir, RF-06).

La arma el backend con datos de SQLite cuando el asistente decide comparar (`compare_product_ids`): el modelo solo
elige qué productos, nunca escribe los valores. Así precio y stock de la tabla son siempre los de la base (RF-07).
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.schemas.catalog import ProductDetail
from app.schemas.chat import ComparisonOut, ComparisonRow
from app.services.catalog import ProductNotFoundError, get_product_detail

MIN_COMPARED = 2
MAX_COMPARED = 4
MAX_SPEC_ROWS = 8
STOCK_LABELS = {"in_stock": "En stock", "low_stock": "Últimas unidades", "out_of_stock": "Sin stock"}


def format_price(amount: float) -> str:
    """Precio en dólares con formato local: 'US$ 1.299,90'."""
    whole, cents = f"{amount:,.2f}".split(".")
    return f"US$ {whole.replace(',', '.')},{cents}"


def _rating(product: ProductDetail) -> str | None:
    if product.rating is None:
        return None
    return f"{product.rating:.1f} ({product.review_count} opiniones)"


def _fixed_rows(products: list[ProductDetail]) -> list[ComparisonRow]:
    def row(attribute: str, value_of: Callable[[ProductDetail], str | None]) -> ComparisonRow:
        return ComparisonRow(attribute=attribute, values={p.product_id: value_of(p) for p in products})

    return [
        row("Producto", lambda p: p.name),
        row("Marca", lambda p: p.brand),
        row("Precio", lambda p: format_price(p.current_price)),
        row("Disponibilidad", lambda p: STOCK_LABELS.get(p.stock_status, p.stock_status) if p.active else "No disponible"),
        row("Valoración", _rating),
        row("Garantía", lambda p: f"{p.warranty_months} meses"),
    ]


def _spec_rows(products: list[ProductDetail]) -> list[ComparisonRow]:
    """Specs que tienen al menos dos de los productos, en el orden en que aparecen."""
    names: list[str] = []
    for product in products:
        for spec in product.specs:
            if spec.name not in names:
                names.append(spec.name)
    rows: list[ComparisonRow] = []
    for name in names:
        values = {p.product_id: next((s.value for s in p.specs if s.name == name), None) for p in products}
        if sum(value is not None for value in values.values()) >= MIN_COMPARED:
            rows.append(ComparisonRow(attribute=name, values=values))
    return rows[:MAX_SPEC_ROWS]


def build_comparison(db: Session, product_ids: list[str]) -> ComparisonOut | None:
    """Devuelve la tabla para 2 a 4 productos existentes; None si no alcanza (no hay nada que comparar)."""
    unique = list(dict.fromkeys(product_ids))[:MAX_COMPARED]
    products: list[ProductDetail] = []
    for product_id in unique:
        try:
            products.append(get_product_detail(db, product_id))
        except ProductNotFoundError:
            continue  # un ID que ya no existe no rompe la respuesta: se compara el resto
    if len(products) < MIN_COMPARED:
        return None
    return ComparisonOut(product_ids=[p.product_id for p in products], rows=[*_fixed_rows(products), *_spec_rows(products)])


MAX_RELATED = 5


def related_products(db: Session, product_id: str, relation_type: str | None = None, limit: int = MAX_RELATED) -> list[dict[str, Any]]:
    """Relacionados (hoja Relations) con precio y stock actuales, de mayor a menor fuerza.

    Lanza ProductNotFoundError si el producto no existe. Los inactivos quedan afuera: no se pueden comprar.
    """
    relations = sorted(get_product_detail(db, product_id).related, key=lambda rel: rel.strength, reverse=True)
    related: list[dict[str, Any]] = []
    for relation in relations:
        if relation_type is not None and relation.relation_type != relation_type:
            continue
        try:
            product = get_product_detail(db, relation.product_id)
        except ProductNotFoundError:
            continue
        if not product.active:
            continue
        related.append(
            {
                "product_id": product.product_id,
                "name": product.name,
                "brand": product.brand,
                "relation_type": relation.relation_type,
                "current_price": product.current_price,
                "available": product.available,
                "stock_status": product.stock_status,
            }
        )
        if len(related) >= limit:
            break
    return related
