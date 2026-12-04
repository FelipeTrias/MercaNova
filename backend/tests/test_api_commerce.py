"""Tests de los endpoints de carrito, checkout y órdenes (contrato de docs/API.md)."""

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from tests.factories import make_product

SESSION = "3f6c9a52-1b2d-4e8f-9a0b-c1d2e3f4a5b6"
CUSTOMER = {"name": "Ana Pérez", "email": "ana@example.com"}
PICKUP = {"type": "pickup", "warehouse_id": "WH-1"}


def _seed(engine: Engine, **product: object) -> None:
    with Session(engine) as db:
        make_product(db, **product)  # type: ignore[arg-type]
        db.commit()


def _order_body(token: str) -> dict:
    return {"session_id": SESSION, "confirmation_token": token, "customer": CUSTOMER, "fulfillment": PICKUP}


def test_flujo_completo_carrito_preview_orden_e_historial(client: TestClient, engine: Engine) -> None:
    _seed(engine, price=149.9, stock={"WH-1": 4})

    cart = client.post("/api/cart/items", json={"session_id": SESSION, "product_id": "MN-TST-0001", "quantity": 2})
    assert cart.status_code == 200 and cart.json()["total"] == 299.8
    assert client.patch("/api/cart/items/MN-TST-0001", json={"session_id": SESSION, "quantity": 1}).json()["total_items"] == 1

    preview = client.post("/api/checkout/preview", json={"session_id": SESSION})
    assert preview.status_code == 200
    token = preview.json()["confirmation_token"]

    created = client.post("/api/orders", json=_order_body(token))
    repeated = client.post("/api/orders", json=_order_body(token))
    assert created.status_code == 201 and repeated.status_code == 200
    assert created.json() == repeated.json()
    order = created.json()
    assert order["order_number"] == "MN-ORD-000001" and order["pickup_warehouse_id"] == "WH-1"
    assert "customer_email" not in order and "ana@example.com" not in created.text

    assert client.get("/api/cart", params={"session_id": SESSION}).json()["items"] == []
    history = client.get("/api/orders", params={"session_id": SESSION}).json()
    assert [h["order_number"] for h in history] == ["MN-ORD-000001"]
    detail = client.get("/api/orders/MN-ORD-000001", params={"session_id": SESSION})
    assert detail.status_code == 200 and detail.json() == order
    assert client.get("/api/orders/MN-ORD-000001", params={"session_id": "otra-sesion-01"}).status_code == 404


def test_errores_del_carrito_con_formato_comun(client: TestClient, engine: Engine) -> None:
    _seed(engine, stock={"WH-1": 1})
    _seed(engine, product_id="MN-TST-0002", active=False)

    too_many = client.post("/api/cart/items", json={"session_id": SESSION, "product_id": "MN-TST-0001", "quantity": 2})
    inactive = client.post("/api/cart/items", json={"session_id": SESSION, "product_id": "MN-TST-0002"})
    missing = client.post("/api/cart/items", json={"session_id": SESSION, "product_id": "MN-TST-0999"})
    over_limit = client.post("/api/cart/items", json={"session_id": SESSION, "product_id": "MN-TST-0001", "quantity": 21})
    not_in_cart = client.delete("/api/cart/items/MN-TST-0001", params={"session_id": SESSION})

    assert (too_many.status_code, too_many.json()["code"], too_many.json()["data"]["available"]) == (409, "INSUFFICIENT_STOCK", 1)
    assert (inactive.status_code, inactive.json()["code"]) == (409, "PRODUCT_INACTIVE")
    assert missing.status_code == 404
    assert (over_limit.status_code, over_limit.json()["code"]) == (422, "VALIDATION_ERROR")
    assert not_in_cart.status_code == 404


def test_preview_con_carrito_vacio_y_orden_con_token_inexistente(client: TestClient) -> None:
    empty = client.post("/api/checkout/preview", json={"session_id": SESSION})
    unknown = client.post("/api/orders", json=_order_body("token-que-no-existe"))

    assert (empty.status_code, empty.json()["code"]) == (400, "EMPTY_CART")
    assert unknown.status_code == 404


def test_orden_rechaza_campos_de_tarjeta(client: TestClient) -> None:
    body = {**_order_body("abc"), "card_number": "4111111111111111"}

    assert client.post("/api/orders", json=body).status_code == 422


def test_delete_cart_vacia(client: TestClient, engine: Engine) -> None:
    _seed(engine)
    client.post("/api/cart/items", json={"session_id": SESSION, "product_id": "MN-TST-0001"})

    response = client.delete("/api/cart", params={"session_id": SESSION})

    assert response.status_code == 200 and response.json()["items"] == []
