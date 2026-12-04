"""Endpoints del catálogo (recorrido Descubrir). Solo validan la entrada y llaman a services/catalog.py."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.catalog import BrandOut, CategoryOut, ProductDetail, ProductFilters, ProductSummary, WarehouseOut
from app.schemas.common import ErrorResponse, Page
from app.services import catalog

router = APIRouter(tags=["catálogo"])

DbSession = Annotated[Session, Depends(get_db)]
PRODUCT_ID_PATTERN = r"^MN-[A-Z]{3}-\d{4}$"


@router.get("/products", response_model=Page[ProductSummary], responses={400: {"model": ErrorResponse}, 422: {"model": ErrorResponse}})
def list_products(db: DbSession, filters: Annotated[ProductFilters, Query()]) -> Page[ProductSummary]:
    """Listado paginado con filtros."""
    return catalog.list_products(db, filters)


@router.get("/products/{product_id}", response_model=ProductDetail, responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}})
def get_product(db: DbSession, product_id: Annotated[str, Path(pattern=PRODUCT_ID_PATTERN)]) -> ProductDetail:
    """Ficha completa de un producto (también inactivos)."""
    return catalog.get_product_detail(db, product_id)


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: DbSession) -> list[CategoryOut]:
    """Categorías con subcategorías."""
    return catalog.list_categories(db)


@router.get("/brands", response_model=list[BrandOut])
def list_brands(db: DbSession) -> list[BrandOut]:
    """Marcas."""
    return catalog.list_brands(db)


@router.get("/warehouses", response_model=list[WarehouseOut])
def list_warehouses(db: DbSession) -> list[WarehouseOut]:
    """Depósitos."""
    return catalog.list_warehouses(db)
