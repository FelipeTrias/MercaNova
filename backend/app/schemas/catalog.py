"""Schemas del catálogo (recorrido Descubrir). Contrato documentado en docs/API.md."""

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import Money, ProductId, StrictModel
from app.services.stock_rules import StockStatus

ProductSort = Literal["relevance", "price_asc", "price_desc", "rating"]
RelationType = Literal["alternative_to", "accessory_for", "often_bought_with"]


class ProductFilters(StrictModel):
    """Filtros de GET /api/products (query params). También los usa el service de catálogo."""

    q: str | None = Field(default=None, max_length=200, description="Texto libre sobre nombre, marca y descripción.")
    category: str | None = None
    subcategory: str | None = None
    brand: str | None = None
    min_price: Money | None = None
    max_price: Money | None = None
    in_stock: bool = False
    include_inactive: bool = False
    sort: ProductSort = "relevance"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=24, ge=1, le=100)


class ProductSummary(StrictModel):
    """Producto en un listado o en una tarjeta del chat. Precio y stock leídos de la base en el momento."""

    product_id: ProductId
    sku: str
    name: str
    brand: str
    category: str
    subcategory: str
    short_description: str
    image_url: str | None = None
    rating: float
    review_count: int
    active: bool
    currency: Literal["USD"] = "USD"
    current_price: Money
    list_price: Money
    discount_percent: int
    available: int = Field(ge=0, description="Suma de available_qty de todos los depósitos.")
    stock_status: StockStatus


class SpecOut(StrictModel):
    """Una especificación técnica."""

    group: str
    name: str
    value: str = Field(description="Valor listo para mostrar, con unidad (ej. '24 in', '2560x1440').")
    value_number: float | None = None
    unit: str | None = None


class WarehouseStockOut(StrictModel):
    """Disponibilidad en un depósito."""

    warehouse_id: str
    warehouse_name: str
    available: int = Field(ge=0)
    pickup_enabled: bool


class DimensionsOut(StrictModel):
    """Dimensiones en centímetros."""

    width_cm: float | None = None
    height_cm: float | None = None
    depth_cm: float | None = None


class RelatedProductOut(StrictModel):
    """Producto relacionado."""

    product_id: ProductId
    name: str
    relation_type: RelationType
    strength: float


class ProductDetail(ProductSummary):
    """Ficha completa de un producto."""

    description: str
    recommended_for: list[str]
    not_recommended_for: list[str]
    key_features: list[str]
    tags: list[str]
    color: str | None = None
    weight_kg: float | None = None
    dimensions: DimensionsOut
    warranty_months: int
    return_days: int
    launch_date: date | None = None
    tax_included: bool
    price_updated_at: datetime
    specs: list[SpecOut]
    stock_by_warehouse: list[WarehouseStockOut]
    related: list[RelatedProductOut]


class SubcategoryOut(StrictModel):
    """Subcategoría."""

    subcategory_id: str
    name: str


class CategoryOut(StrictModel):
    """Categoría con sus subcategorías y cantidad de productos activos."""

    category_id: str
    name: str
    product_count: int = Field(ge=0)
    subcategories: list[SubcategoryOut]


class BrandOut(StrictModel):
    """Marca."""

    brand_id: str
    name: str
    country_of_origin: str
    positioning: str


class WarehouseOut(StrictModel):
    """Depósito (para elegir retiro en el checkout)."""

    warehouse_id: str
    name: str
    city: str
    department: str
    pickup_enabled: bool
    shipping_enabled: bool
