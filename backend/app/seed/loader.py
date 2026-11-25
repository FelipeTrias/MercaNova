"""Lectura y validación del Excel de la cátedra (Excel → registros Pydantic validados).

Sigue el estilo del loader de la demo de clase: valida que existan las hojas, que no estén vacías, que estén las
columnas requeridas, cada fila con model_validate (informando la fila del Excel), IDs duplicados y referencias
entre hojas. Es la única puerta de entrada del Excel: después la fuente de verdad es SQLite (D-17).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import openpyxl
from openpyxl.workbook.workbook import Workbook
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class ProductLoadError(Exception):
    """El Excel no existe, no se puede leer o tiene datos inválidos."""


class _SheetRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Las celdas vacías llegan como None o "": las normalizamos a None.
    @field_validator("*", mode="before")
    @classmethod
    def _empty_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class ProductRecord(_SheetRecord):
    """Fila de la hoja Products."""

    product_id: str = Field(min_length=1)
    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    brand_id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    subcategory: str = Field(min_length=1)
    short_description: str = Field(min_length=1)
    description: str = Field(min_length=1)
    recommended_for: str | None = None
    not_recommended_for: str | None = None
    key_features: str | None = None
    tags: str | None = None
    color: str | None = None
    weight_kg: float | None = Field(default=None, ge=0)
    width_cm: float | None = Field(default=None, ge=0)
    height_cm: float | None = Field(default=None, ge=0)
    depth_cm: float | None = Field(default=None, ge=0)
    warranty_months: int = Field(ge=0)
    return_days: int = Field(ge=0)
    rating: float = Field(ge=0, le=5)
    review_count: int = Field(ge=0)
    launch_date: date | None = None
    active: bool
    image_url: str | None = None

    @field_validator("launch_date", mode="before")
    @classmethod
    def _datetime_to_date(cls, value: Any) -> Any:
        return value.date() if isinstance(value, datetime) else value


class SpecRecord(_SheetRecord):
    """Fila de la hoja Specifications."""

    product_id: str = Field(min_length=1)
    attribute_group: str = Field(min_length=1)
    attribute_name: str = Field(min_length=1)
    value_text: str | None = None
    value_number: float | None = None
    unit: str | None = None

    @field_validator("value_text", "unit", mode="before")
    @classmethod
    def _number_to_text(cls, value: Any) -> Any:
        return str(value) if isinstance(value, int | float) and not isinstance(value, bool) else value


class PriceRecord(_SheetRecord):
    """Fila de la hoja Pricing."""

    product_id: str = Field(min_length=1)
    currency: Literal["USD"]
    list_price: float = Field(gt=0)
    current_price: float = Field(gt=0)
    discount_percent: int = Field(ge=0, le=100)
    tax_included: bool
    price_updated_at: datetime


class InventoryRecord(_SheetRecord):
    """Fila de la hoja Inventory."""

    product_id: str = Field(min_length=1)
    warehouse_id: str = Field(min_length=1)
    on_hand_qty: int = Field(ge=0)
    reserved_qty: int = Field(ge=0)
    available_qty: int = Field(ge=0)
    inventory_status: Literal["In stock", "Low stock", "Out of stock"]
    inventory_updated_at: datetime


class WarehouseRecord(_SheetRecord):
    """Fila de la hoja Warehouses."""

    warehouse_id: str = Field(min_length=1)
    warehouse_name: str = Field(min_length=1)
    city: str = Field(min_length=1)
    department: str = Field(min_length=1)
    country: str = Field(min_length=1)
    pickup_enabled: bool
    shipping_enabled: bool


class CategoryRecord(_SheetRecord):
    """Fila de la hoja Categories (una por subcategoría)."""

    category_id: str = Field(min_length=1)
    category_name: str = Field(min_length=1)
    subcategory_id: str = Field(min_length=1)
    subcategory_name: str = Field(min_length=1)
    department: str = Field(min_length=1)
    sort_order: int


class BrandRecord(_SheetRecord):
    """Fila de la hoja Brands."""

    brand_id: str = Field(min_length=1)
    brand_name: str = Field(min_length=1)
    country_of_origin: str = Field(min_length=1)
    positioning: str = Field(min_length=1)


class RelationRecord(_SheetRecord):
    """Fila de la hoja Relations."""

    product_id: str = Field(min_length=1)
    related_product_id: str = Field(min_length=1)
    relation_type: Literal["alternative_to", "accessory_for", "often_bought_with"]
    strength: float = Field(ge=0, le=1)


# Hoja → (modelo de la fila, columnas que forman la clave única).
SHEETS: dict[str, tuple[type[_SheetRecord], tuple[str, ...]]] = {
    "Products": (ProductRecord, ("product_id",)),
    "Specifications": (SpecRecord, ("product_id", "attribute_group", "attribute_name")),
    "Pricing": (PriceRecord, ("product_id",)),
    "Inventory": (InventoryRecord, ("product_id", "warehouse_id")),
    "Warehouses": (WarehouseRecord, ("warehouse_id",)),
    "Categories": (CategoryRecord, ("subcategory_id",)),
    "Brands": (BrandRecord, ("brand_id",)),
    "Relations": (RelationRecord, ("product_id", "related_product_id", "relation_type")),
}

REQUIRED_COLUMNS: dict[str, tuple[str, ...]] = {sheet: tuple(model.model_fields) for sheet, (model, _) in SHEETS.items()}


@dataclass(frozen=True)
class CatalogData:
    """Contenido validado de las 8 hojas del Excel."""

    products: list[ProductRecord]
    specs: list[SpecRecord]
    prices: list[PriceRecord]
    inventory: list[InventoryRecord]
    warehouses: list[WarehouseRecord]
    categories: list[CategoryRecord]
    brands: list[BrandRecord]
    relations: list[RelationRecord]


# Lee el Excel completo, valida cada hoja y las referencias entre hojas.
def load_catalog(path: str | Path) -> CatalogData:
    """Devuelve los registros validados del dataset o lanza ProductLoadError."""
    excel_path = Path(path)
    if not excel_path.is_file():
        raise ProductLoadError(
            f"No se encontró el dataset en '{excel_path}'. Verificá DATASET_PATH en .env "
            "(por defecto data/MercaNova_dataset_obligatorio_2.xlsx)."
        )
    try:
        workbook = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    except Exception as error:
        raise ProductLoadError(f"No se pudo abrir el Excel '{excel_path}': {error}") from error
    try:
        sheets = {sheet: _read_sheet(workbook, sheet) for sheet in SHEETS}
    finally:
        workbook.close()
    data = CatalogData(
        products=sheets["Products"],  # type: ignore[arg-type]
        specs=sheets["Specifications"],  # type: ignore[arg-type]
        prices=sheets["Pricing"],  # type: ignore[arg-type]
        inventory=sheets["Inventory"],  # type: ignore[arg-type]
        warehouses=sheets["Warehouses"],  # type: ignore[arg-type]
        categories=sheets["Categories"],  # type: ignore[arg-type]
        brands=sheets["Brands"],  # type: ignore[arg-type]
        relations=sheets["Relations"],  # type: ignore[arg-type]
    )
    validate_references(data)
    return data


# Lee una hoja: valida existencia, columnas, cada fila y claves duplicadas.
def _read_sheet(workbook: Workbook, sheet: str) -> list[_SheetRecord]:
    """Convierte las filas de una hoja en registros del modelo correspondiente."""
    if sheet not in workbook.sheetnames:
        raise ProductLoadError(f"Falta la hoja '{sheet}' en el Excel. Hojas encontradas: {', '.join(workbook.sheetnames)}.")
    model, key_fields = SHEETS[sheet]
    rows = workbook[sheet].iter_rows(values_only=True)
    header_row = next(rows, None)
    if header_row is None:
        raise ProductLoadError(f"La hoja '{sheet}' está vacía.")
    header = [str(cell).strip() if cell is not None else "" for cell in header_row]
    missing = [column for column in REQUIRED_COLUMNS[sheet] if column not in header]
    if missing:
        raise ProductLoadError(f"A la hoja '{sheet}' le faltan las columnas: {', '.join(missing)}.")

    records: list[_SheetRecord] = []
    for row_number, row in enumerate(rows, start=2):
        if row is None or all(cell is None for cell in row):
            continue
        values = {column: row[index] if index < len(row) else None for index, column in enumerate(header) if column in model.model_fields}
        try:
            records.append(model.model_validate(values))
        except ValidationError as error:
            raise ProductLoadError(f"Fila {row_number} inválida en la hoja '{sheet}': {_describe(error)}") from error
    if not records:
        raise ProductLoadError(f"La hoja '{sheet}' no tiene filas de datos.")
    _check_unique(records, key_fields, sheet)
    return records


# Verifica que no haya dos filas con la misma clave.
def _check_unique(records: Iterable[_SheetRecord], key_fields: tuple[str, ...], sheet: str) -> None:
    """Lanza ProductLoadError si hay claves duplicadas en la hoja."""
    seen: set[tuple[Any, ...]] = set()
    for record in records:
        key = tuple(getattr(record, field) for field in key_fields)
        if key in seen:
            raise ProductLoadError(f"Clave duplicada en la hoja '{sheet}': {dict(zip(key_fields, key, strict=True))}.")
        seen.add(key)


# Valida las relaciones entre hojas y el invariante de stock del dataset.
def validate_references(data: CatalogData) -> None:
    """Verifica que todo product_id, brand_id y warehouse_id referenciado exista."""
    product_ids = {p.product_id for p in data.products}
    brand_ids = {b.brand_id for b in data.brands}
    warehouse_ids = {w.warehouse_id for w in data.warehouses}

    skus = [p.sku for p in data.products]
    if len(skus) != len(set(skus)):
        raise ProductLoadError("Hay SKUs duplicados en la hoja 'Products'.")
    for product in data.products:
        if product.brand_id not in brand_ids:
            raise ProductLoadError(f"El producto {product.product_id} usa la marca {product.brand_id}, que no existe en 'Brands'.")
    for sheet, items in (("Specifications", data.specs), ("Pricing", data.prices), ("Inventory", data.inventory)):
        for item in items:
            if item.product_id not in product_ids:
                raise ProductLoadError(f"La hoja '{sheet}' referencia el producto {item.product_id}, que no existe en 'Products'.")
    for relation in data.relations:
        for product_id in (relation.product_id, relation.related_product_id):
            if product_id not in product_ids:
                raise ProductLoadError(f"La hoja 'Relations' referencia el producto {product_id}, que no existe en 'Products'.")
    for item in data.inventory:
        if item.warehouse_id not in warehouse_ids:
            raise ProductLoadError(f"La hoja 'Inventory' referencia el depósito {item.warehouse_id}, que no existe en 'Warehouses'.")
        if item.available_qty != item.on_hand_qty - item.reserved_qty:
            raise ProductLoadError(
                f"Inventario inconsistente para {item.product_id} en {item.warehouse_id}: "
                "available_qty debe ser on_hand_qty - reserved_qty."
            )
    priced = {p.product_id for p in data.prices}
    missing_prices = product_ids - priced
    if missing_prices:
        raise ProductLoadError(f"Hay productos sin precio en 'Pricing': {', '.join(sorted(missing_prices)[:5])}.")


# Resume un ValidationError de Pydantic en una línea legible.
def _describe(error: ValidationError) -> str:
    """Devuelve 'campo: mensaje' por cada error de validación."""
    return "; ".join(f"{'.'.join(str(p) for p in item['loc'])}: {item['msg']}" for item in error.errors())
