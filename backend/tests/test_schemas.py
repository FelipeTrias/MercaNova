"""Tests del contrato de la API: validaciones de los schemas compartidos."""

import pytest
from pydantic import ValidationError

from app.schemas.catalog import ProductFilters
from app.schemas.chat import ChatRequest
from app.schemas.commerce import AddCartItemRequest, CreateOrderRequest

SESSION = "3f1c2b9e-1111-4a2b-9c3d-000000000001"


def test_add_cart_item_valida_cantidad_y_formato_de_id() -> None:
    assert AddCartItemRequest(session_id=SESSION, product_id="MN-HEA-0001").quantity == 1
    for bad in ({"product_id": "auriculares"}, {"product_id": "MN-HEA-0001", "quantity": 0}, {"product_id": "MN-HEA-0001", "quantity": 21}):
        with pytest.raises(ValidationError):
            AddCartItemRequest.model_validate({"session_id": SESSION, **bad})


def test_create_order_distingue_envio_y_retiro() -> None:
    base = {"session_id": SESSION, "confirmation_token": "tok", "customer": {"name": "Ana Pérez", "email": "ana@example.com"}}

    shipping = CreateOrderRequest.model_validate({**base, "fulfillment": {"type": "shipping", "address": "Av. Italia 1234"}})
    pickup = CreateOrderRequest.model_validate({**base, "fulfillment": {"type": "pickup", "warehouse_id": "WH-MVD-CEN"}})

    assert shipping.fulfillment.type == "shipping"
    assert pickup.fulfillment.type == "pickup"
    assert pickup.payment_method == "fictitious"


@pytest.mark.parametrize(
    "change",
    [
        {"fulfillment": {"type": "pickup"}},
        {"customer": {"name": "Ana", "email": "no-es-un-email"}},
        {"payment_method": "credit_card"},
        {"card_number": "4111111111111111"},
    ],
)
def test_create_order_rechaza_datos_invalidos_o_de_tarjeta(change: dict) -> None:
    base = {
        "session_id": SESSION,
        "confirmation_token": "tok",
        "customer": {"name": "Ana Pérez", "email": "ana@example.com"},
        "fulfillment": {"type": "shipping", "address": "Av. Italia 1234"},
    }
    with pytest.raises(ValidationError):
        CreateOrderRequest.model_validate({**base, **change})


def test_chat_request_limita_el_largo_del_mensaje() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(session_id=SESSION, message="a" * 1001)
    with pytest.raises(ValidationError):
        ChatRequest(session_id=SESSION, message="   ")


def test_product_filters_tiene_defaults_y_limites() -> None:
    filters = ProductFilters()

    assert (filters.page, filters.page_size, filters.sort, filters.include_inactive) == (1, 24, "relevance", False)
    with pytest.raises(ValidationError):
        ProductFilters(page_size=500)
