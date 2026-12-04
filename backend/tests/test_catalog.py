"""Tests del service de catálogo (services/catalog.py)."""

import pytest
from sqlalchemy.orm import Session

from app.schemas.catalog import ProductFilters
from app.services import catalog
from app.services.catalog import CatalogError, ProductNotFoundError
from tests.catalog_data import seed_small_catalog


@pytest.fixture
def db(db_session: Session) -> Session:
    seed_small_catalog(db_session)
    return db_session


def _ids(db: Session, **filters: object) -> list[str]:
    return [p.product_id for p in catalog.list_products(db, ProductFilters(**filters)).items]


def test_list_products_excluye_inactivos_por_defecto(db: Session) -> None:
    page = catalog.list_products(db, ProductFilters())

    assert page.total == 4
    assert "MN-HEA-0009" not in [p.product_id for p in page.items]


def test_list_products_incluye_inactivos_si_se_pide(db: Session) -> None:
    assert "MN-HEA-0009" in _ids(db, include_inactive=True)


def test_list_products_suma_stock_de_todos_los_depositos_y_calcula_estado(db: Session) -> None:
    items = {p.product_id: p for p in catalog.list_products(db, ProductFilters()).items}

    assert items["MN-HEA-0001"].available == 7
    assert items["MN-HEA-0001"].stock_status == "in_stock"
    assert items["MN-HEA-0002"].stock_status == "low_stock"
    assert items["MN-HEA-0003"].stock_status == "out_of_stock"
    assert items["MN-HEA-0001"].current_price == 150.0


def test_list_products_filtra_por_categoria_marca_precio_y_stock(db: Session) -> None:
    assert set(_ids(db, category="headphones")) == {"MN-HEA-0001", "MN-HEA-0002", "MN-HEA-0003"}
    assert _ids(db, brand="Aether") == ["MN-HEA-0001"]
    assert set(_ids(db, min_price=50, max_price=150)) == {"MN-HEA-0001", "MN-HEA-0002"}
    assert "MN-HEA-0003" not in _ids(db, in_stock=True)


def test_list_products_busca_texto_por_palabras(db: Session) -> None:
    assert _ids(db, q="gaming headphones") == ["MN-HEA-0002"]
    assert _ids(db, q="nada que exista") == []


def test_list_products_ordena_y_pagina(db: Session) -> None:
    assert _ids(db, sort="price_asc")[0] == "MN-HEA-0003"
    assert _ids(db, sort="price_desc")[0] == "MN-MON-0001"
    page = catalog.list_products(db, ProductFilters(sort="price_asc", page=2, page_size=3))
    assert page.total == 4
    assert [p.product_id for p in page.items] == ["MN-MON-0001"]


def test_list_products_rechaza_rango_de_precio_invertido(db: Session) -> None:
    with pytest.raises(CatalogError, match="mínimo"):
        catalog.list_products(db, ProductFilters(min_price=200, max_price=100))


def test_get_product_detail_trae_specs_stock_por_deposito_y_relacionados_activos(db: Session) -> None:
    detail = catalog.get_product_detail(db, "MN-MON-0001")

    assert [s.value for s in detail.specs] == ["24 in", "2560x1440"]
    assert detail.recommended_for == ["office work"]
    assert detail.stock_by_warehouse[0].warehouse_id == "WH-1"

    headphones = catalog.get_product_detail(db, "MN-HEA-0001")
    assert [r.product_id for r in headphones.related] == ["MN-HEA-0002"]  # el inactivo no aparece
    assert headphones.not_recommended_for == ["gaming"]


def test_get_product_detail_devuelve_inactivos(db: Session) -> None:
    assert catalog.get_product_detail(db, "MN-HEA-0009").active is False


def test_get_product_detail_inexistente_lanza_not_found(db: Session) -> None:
    with pytest.raises(ProductNotFoundError):
        catalog.get_product_detail(db, "MN-XXX-9999")


def test_list_categories_agrupa_subcategorias_y_cuenta_activos(db: Session) -> None:
    categories = {c.name: c for c in catalog.list_categories(db)}

    assert categories["Headphones"].product_count == 3
    assert [s.name for s in categories["Headphones"].subcategories] == ["Wireless", "Gaming"]
    assert categories["Monitors"].product_count == 1


def test_list_brands_y_warehouses(db: Session) -> None:
    assert [b.name for b in catalog.list_brands(db)] == ["Aether", "TestBrand"]
    assert [w.warehouse_id for w in catalog.list_warehouses(db)] == ["WH-1", "WH-2"]


@pytest.mark.parametrize(
    ("text", "number", "unit", "expected"),
    [("2560x1440", None, None, "2560x1440"), (None, 24.0, "in", "24 in"), (None, 1.5, "kg", "1.5 kg"), ("16 GB", 16.0, "GB", "16 GB"), (None, None, None, "")],
)
def test_format_spec_value(text: str | None, number: float | None, unit: str | None, expected: str) -> None:
    assert catalog.format_spec_value(text, number, unit) == expected
