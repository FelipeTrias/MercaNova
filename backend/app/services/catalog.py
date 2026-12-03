"""Catálogo (recorrido Descubrir): listado con filtros, ficha, categorías, marcas y depósitos.

Workflow determinístico sobre SQLite: precio y stock se leen de `prices` e `inventory` en cada consulta (D-06).
Lo usan los routers de `api/catalog.py`, la búsqueda del asistente (`services/search.py`) y las tools de catálogo.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Brand, Category, InventoryItem, Price, Product, ProductRelation, Warehouse
from app.errors import DomainError, NotFoundError
from app.schemas.catalog import (
    BrandOut,
    CategoryOut,
    DimensionsOut,
    ProductDetail,
    ProductFilters,
    ProductSummary,
    RelatedProductOut,
    SpecOut,
    SubcategoryOut,
    WarehouseOut,
    WarehouseStockOut,
)
from app.schemas.common import Page
from app.services.stock_rules import from_cents, stock_status, to_cents

# Separador de los campos de lista del Excel ("office work; video calls").
LIST_SEPARATOR = ";"


class CatalogError(DomainError):
    """Error de negocio del catálogo (filtro inválido, categoría o marca inexistente)."""


class ProductNotFoundError(NotFoundError):
    """El producto pedido no existe (404)."""


@dataclass(frozen=True)
class CatalogScope:
    """Filtros estructurados que comparten el listado y la búsqueda del asistente (sin texto ni paginación)."""

    category: str | None = None
    subcategory: str | None = None
    brand: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    in_stock: bool = False
    include_inactive: bool = False


# Subconsulta con el disponible total por producto (suma de todos los depósitos).
def _availability_subquery():  # type: ignore[no-untyped-def]
    """Devuelve (product_id, available) agrupado por producto."""
    return (
        select(InventoryItem.product_id, func.sum(InventoryItem.available_qty).label("available"))
        .group_by(InventoryItem.product_id)
        .subquery()
    )


# Convierte el texto "a; b; c" del Excel en una lista limpia.
def split_list(value: str | None) -> list[str]:
    """Devuelve los elementos no vacíos de un campo de lista del dataset."""
    if not value:
        return []
    return [item.strip() for item in value.split(LIST_SEPARATOR) if item.strip()]


# Valida el rango de precios antes de consultar.
def _validate_scope(scope: CatalogScope) -> None:
    """Lanza CatalogError si el rango de precios es imposible."""
    if scope.min_price is not None and scope.max_price is not None and scope.min_price > scope.max_price:
        raise CatalogError(f"El precio mínimo ({scope.min_price}) no puede ser mayor que el máximo ({scope.max_price}).")


# Arma la consulta base (producto + precio + disponible) aplicando los filtros estructurados.
def _scoped_query(scope: CatalogScope) -> tuple[Select, object]:
    """Devuelve el SELECT filtrado y la columna `available` para ordenar o leer."""
    _validate_scope(scope)
    availability = _availability_subquery()
    available = func.coalesce(availability.c.available, 0)
    query = (
        select(Product, available.label("available"))
        .join(Product.brand)
        .join(Product.price)
        .outerjoin(availability, availability.c.product_id == Product.product_id)
        .options(selectinload(Product.brand), selectinload(Product.price))
    )
    conditions = []
    if not scope.include_inactive:
        conditions.append(Product.active.is_(True))
    if scope.category:
        conditions.append(func.lower(Product.category) == scope.category.strip().lower())
    if scope.subcategory:
        conditions.append(func.lower(Product.subcategory) == scope.subcategory.strip().lower())
    if scope.brand:
        conditions.append(func.lower(Brand.name) == scope.brand.strip().lower())
    if scope.min_price is not None:
        conditions.append(Price.current_price_cents >= to_cents(scope.min_price))
    if scope.max_price is not None:
        conditions.append(Price.current_price_cents <= to_cents(scope.max_price))
    if scope.in_stock:
        conditions.append(available > 0)
    if conditions:
        query = query.where(and_(*conditions))
    return query, available


# Condición de texto simple: cada palabra tiene que aparecer en nombre, marca o descripciones.
def _text_condition(q: str):  # type: ignore[no-untyped-def]
    """Devuelve un AND de ORs con LIKE por palabra (búsqueda simple, no semántica)."""
    terms = [term for term in q.lower().split() if term]
    fields = (Product.name, Brand.name, Product.short_description, Product.description, Product.tags)
    return and_(*(or_(*(func.lower(field).contains(term, autoescape=True) for field in fields)) for term in terms))


# Convierte un producto y su disponible en el schema de listado.
def to_summary(product: Product, available: int) -> ProductSummary:
    """Arma ProductSummary con precio en USD y estado de stock calculado."""
    price = product.price
    return ProductSummary(
        product_id=product.product_id,
        sku=product.sku,
        name=product.name,
        brand=product.brand.name,
        category=product.category,
        subcategory=product.subcategory,
        short_description=product.short_description,
        image_url=product.image_url,
        rating=product.rating,
        review_count=product.review_count,
        active=product.active,
        currency="USD",
        current_price=from_cents(price.current_price_cents),
        list_price=from_cents(price.list_price_cents),
        discount_percent=price.discount_percent,
        available=available,
        stock_status=stock_status(available),
    )


# Listado paginado del catálogo con filtros (GET /api/products).
def list_products(db: Session, filters: ProductFilters) -> Page[ProductSummary]:
    """Devuelve la página pedida de productos con precio y stock actuales."""
    scope = CatalogScope(
        category=filters.category,
        subcategory=filters.subcategory,
        brand=filters.brand,
        min_price=filters.min_price,
        max_price=filters.max_price,
        in_stock=filters.in_stock,
        include_inactive=filters.include_inactive,
    )
    query, available = _scoped_query(scope)
    if filters.q and filters.q.strip():
        query = query.where(_text_condition(filters.q))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {
        "price_asc": (Price.current_price_cents.asc(), Product.product_id),
        "price_desc": (Price.current_price_cents.desc(), Product.product_id),
        "rating": (Product.rating.desc(), Product.review_count.desc(), Product.product_id),
        # Sin búsqueda semántica en el listado: "relevancia" = mejor valorados primero.
        "relevance": (Product.rating.desc(), Product.review_count.desc(), Product.product_id),
    }[filters.sort]
    rows = db.execute(query.order_by(*order).offset((filters.page - 1) * filters.page_size).limit(filters.page_size)).all()
    items = [to_summary(product, int(avail)) for product, avail in rows]
    return Page[ProductSummary](items=items, total=total, page=filters.page, page_size=filters.page_size)


# Productos que cumplen los filtros estructurados (los usa la búsqueda del asistente).
def scoped_summaries(db: Session, scope: CatalogScope) -> dict[str, ProductSummary]:
    """Devuelve {product_id: ProductSummary} de todos los productos dentro del alcance."""
    query, _available = _scoped_query(scope)
    return {product.product_id: to_summary(product, int(avail)) for product, avail in db.execute(query).all()}


# Resúmenes de una lista de IDs, en el mismo orden (los que no existen se omiten).
def summaries_by_ids(db: Session, product_ids: Sequence[str]) -> list[ProductSummary]:
    """Devuelve ProductSummary de los IDs pedidos respetando el orden recibido."""
    if not product_ids:
        return []
    query, _available = _scoped_query(CatalogScope(include_inactive=True))
    rows = db.execute(query.where(Product.product_id.in_(product_ids))).all()
    by_id = {product.product_id: to_summary(product, int(avail)) for product, avail in rows}
    return [by_id[pid] for pid in product_ids if pid in by_id]


# Ficha completa de un producto (GET /api/products/{id}); los inactivos también se devuelven.
def get_product_detail(db: Session, product_id: str) -> ProductDetail:
    """Devuelve ProductDetail o lanza ProductNotFoundError."""
    product = db.scalar(
        select(Product)
        .where(Product.product_id == product_id)
        .options(
            selectinload(Product.brand),
            selectinload(Product.price),
            selectinload(Product.specs),
            selectinload(Product.inventory).selectinload(InventoryItem.warehouse),
        )
    )
    if product is None or product.price is None:
        raise ProductNotFoundError(f"No existe el producto {product_id}. Revisá el ID o buscalo en el catálogo.")
    stock = sorted(product.inventory, key=lambda item: item.warehouse_id)
    available = sum(item.available_qty for item in stock)
    summary = to_summary(product, available)
    return ProductDetail(
        **summary.model_dump(),
        description=product.description,
        recommended_for=split_list(product.recommended_for),
        not_recommended_for=split_list(product.not_recommended_for),
        key_features=split_list(product.key_features),
        tags=split_list(product.tags),
        color=product.color,
        weight_kg=product.weight_kg,
        dimensions=DimensionsOut(width_cm=product.width_cm, height_cm=product.height_cm, depth_cm=product.depth_cm),
        warranty_months=product.warranty_months,
        return_days=product.return_days,
        launch_date=product.launch_date,
        tax_included=product.price.tax_included,
        price_updated_at=product.price.price_updated_at,
        specs=[
            SpecOut(
                group=spec.attribute_group,
                name=spec.attribute_name,
                value=format_spec_value(spec.value_text, spec.value_number, spec.unit),
                value_number=spec.value_number,
                unit=spec.unit,
            )
            for spec in product.specs
        ],
        stock_by_warehouse=[
            WarehouseStockOut(
                warehouse_id=item.warehouse_id,
                warehouse_name=item.warehouse.name,
                available=item.available_qty,
                pickup_enabled=item.warehouse.pickup_enabled,
            )
            for item in stock
        ],
        related=_related(db, product_id),
    )


# Texto listo para mostrar de una spec: "24 in", "2560x1440", "Yes".
def format_spec_value(value_text: str | None, value_number: float | None, unit: str | None) -> str:
    """Prioriza el texto; si no hay, usa el número (sin .0 si es entero) con su unidad."""
    if value_text not in (None, ""):
        base = str(value_text)
    elif value_number is not None:
        base = str(int(value_number)) if float(value_number).is_integer() else str(value_number)
    else:
        return ""
    if unit and not base.endswith(unit):
        return f"{base} {unit}"
    return base


# Productos relacionados que existen y están activos, más fuertes primero.
def _related(db: Session, product_id: str) -> list[RelatedProductOut]:
    """Devuelve las relaciones del producto hacia productos activos."""
    rows = db.execute(
        select(ProductRelation, Product.name)
        .join(Product, Product.product_id == ProductRelation.related_product_id)
        .where(ProductRelation.product_id == product_id, Product.active.is_(True))
        .order_by(ProductRelation.strength.desc(), ProductRelation.id)
    ).all()
    return [
        RelatedProductOut(product_id=rel.related_product_id, name=name, relation_type=rel.relation_type, strength=rel.strength)  # type: ignore[arg-type]
        for rel, name in rows
    ]


# Categorías con subcategorías y cantidad de productos activos (GET /api/categories).
def list_categories(db: Session) -> list[CategoryOut]:
    """Agrupa la tabla de subcategorías por categoría, en el orden del dataset."""
    rows = db.scalars(select(Category).order_by(Category.sort_order, Category.subcategory_id)).all()
    counts: dict[str, int] = {
        name: count
        for name, count in db.execute(select(Product.category, func.count()).where(Product.active.is_(True)).group_by(Product.category)).all()
    }
    grouped: dict[str, CategoryOut] = {}
    for row in rows:
        category = grouped.get(row.category_id)
        if category is None:
            category = CategoryOut(category_id=row.category_id, name=row.category_name, product_count=counts.get(row.category_name, 0), subcategories=[])
            grouped[row.category_id] = category
        category.subcategories.append(SubcategoryOut(subcategory_id=row.subcategory_id, name=row.subcategory_name))
    return list(grouped.values())


# Marcas ordenadas por nombre (GET /api/brands).
def list_brands(db: Session) -> list[BrandOut]:
    """Devuelve todas las marcas."""
    return [
        BrandOut(brand_id=b.brand_id, name=b.name, country_of_origin=b.country_of_origin, positioning=b.positioning)
        for b in db.scalars(select(Brand).order_by(Brand.name)).all()
    ]


# Depósitos (GET /api/warehouses).
def list_warehouses(db: Session) -> list[WarehouseOut]:
    """Devuelve todos los depósitos ordenados por ID."""
    return [
        WarehouseOut(
            warehouse_id=w.warehouse_id,
            name=w.name,
            city=w.city,
            department=w.department,
            pickup_enabled=w.pickup_enabled,
            shipping_enabled=w.shipping_enabled,
        )
        for w in db.scalars(select(Warehouse).order_by(Warehouse.warehouse_id)).all()
    ]


# Nombres válidos de categorías y marcas (para que la tool explique un filtro mal escrito).
def known_names(db: Session) -> tuple[list[str], list[str]]:
    """Devuelve (categorías, marcas) existentes, ordenadas."""
    categories = sorted(set(db.scalars(select(Category.category_name)).all()))
    brands = sorted(db.scalars(select(Brand.name)).all())
    return categories, brands
