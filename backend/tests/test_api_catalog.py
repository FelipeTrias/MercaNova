"""Tests de los endpoints del catálogo (api/catalog.py)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from tests.catalog_data import seed_small_catalog


@pytest.fixture
def api(client: TestClient, engine: Engine) -> TestClient:
    with Session(engine) as session:
        seed_small_catalog(session)
    return client


def test_get_products_devuelve_pagina_con_filtros(api: TestClient) -> None:
    response = api.get("/api/products", params={"category": "Headphones", "in_stock": "true", "sort": "price_asc"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [p["product_id"] for p in body["items"]] == ["MN-HEA-0002", "MN-HEA-0001"]
    assert body["items"][0]["currency"] == "USD"
    assert body["page"] == 1 and body["page_size"] == 24


def test_get_products_valida_query_params(api: TestClient) -> None:
    response = api.get("/api/products", params={"page_size": 500})

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("params", [{"min_price": "inf"}, {"max_price": "1e40"}])
def test_get_products_precio_fuera_de_rango_es_400_y_no_500(api: TestClient, params: dict[str, str]) -> None:
    response = api.get("/api/products", params=params)

    assert response.status_code == 400
    assert response.json()["code"] == "DOMAIN_ERROR"


def test_get_products_rango_invertido_es_400(api: TestClient) -> None:
    response = api.get("/api/products", params={"min_price": 300, "max_price": 100})

    assert response.status_code == 400
    assert response.json()["code"] == "DOMAIN_ERROR"


def test_get_product_detail(api: TestClient) -> None:
    response = api.get("/api/products/MN-MON-0001")

    assert response.status_code == 200
    body = response.json()
    assert body["specs"][0] == {"group": "Display", "name": "Screen size", "value": "24 in", "value_number": 24.0, "unit": "in"}
    assert body["dimensions"] == {"width_cm": None, "height_cm": None, "depth_cm": None}


def test_get_product_detail_inexistente_es_404(api: TestClient) -> None:
    response = api.get("/api/products/MN-XXX-9999")

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_get_product_detail_id_mal_formado_es_422(api: TestClient) -> None:
    assert api.get("/api/products/auriculares").status_code == 422


def test_get_categories_brands_warehouses(api: TestClient) -> None:
    categories = api.get("/api/categories").json()
    brands = api.get("/api/brands").json()
    warehouses = api.get("/api/warehouses").json()

    assert categories[0]["name"] == "Headphones" and categories[0]["product_count"] == 3
    assert {b["name"] for b in brands} == {"Aether", "TestBrand"}
    assert warehouses[0] == {"warehouse_id": "WH-1", "name": "Depósito WH-1", "city": "Montevideo", "department": "Montevideo", "pickup_enabled": True, "shipping_enabled": True}
