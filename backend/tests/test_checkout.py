"""Tests de services/checkout.py: preview con token, carrito vacío, stock e inactivos (CL-06)."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.db.models import CheckoutPreview, Product
from app.services import cart, checkout
from tests.factories import make_product

SESSION = "session-checkout-01"
NOW = datetime(2026, 12, 4, 10, 0, 0)


def test_preview_valida_y_guarda_la_foto_con_token(db_session: Session) -> None:
    make_product(db_session, price=149.9, stock={"WH-1": 3})
    cart.add_item(db_session, SESSION, "MN-TST-0001", 2)

    preview = checkout.create_preview(db_session, SESSION, now=NOW, ttl_seconds=600)

    assert len(preview.confirmation_token) == 32
    assert preview.expires_at.replace(tzinfo=None) == NOW + timedelta(seconds=600)
    assert [(line.product_id, line.quantity, line.unit_price) for line in preview.lines] == [("MN-TST-0001", 2, 149.9)]
    assert preview.total == pytest.approx(299.8)
    assert "compra ficticia" in preview.message
    stored = db_session.get(CheckoutPreview, preview.confirmation_token)
    assert stored is not None and stored.total_cents == 29980 and stored.used_at is None


def test_cada_preview_tiene_un_token_distinto(db_session: Session) -> None:
    make_product(db_session)
    cart.add_item(db_session, SESSION, "MN-TST-0001")

    first = checkout.create_preview(db_session, SESSION)
    second = checkout.create_preview(db_session, SESSION)

    assert first.confirmation_token != second.confirmation_token


def test_preview_con_carrito_vacio_es_400(db_session: Session) -> None:
    with pytest.raises(checkout.CheckoutError) as error:
        checkout.create_preview(db_session, SESSION)

    assert (error.value.status_code, error.value.code) == (400, "EMPTY_CART")


def test_preview_con_stock_insuficiente_lista_las_lineas(db_session: Session) -> None:
    product = make_product(db_session, stock={"WH-1": 3})
    cart.add_item(db_session, SESSION, "MN-TST-0001", 3)
    product.inventory[0].available_qty = 1
    product.inventory[0].on_hand_qty = 1
    db_session.commit()

    with pytest.raises(checkout.CartNotPurchasableError) as error:
        checkout.create_preview(db_session, SESSION)

    assert error.value.code == "INSUFFICIENT_STOCK"
    assert error.value.data["lines"][0] == {
        "product_id": "MN-TST-0001", "name": "Test Product", "requested": 3, "available": 1, "reason": "insufficient_stock"
    }  # fmt: skip


def test_preview_con_producto_dado_de_baja_es_product_inactive(db_session: Session) -> None:
    make_product(db_session)
    cart.add_item(db_session, SESSION, "MN-TST-0001")
    product = db_session.get(Product, "MN-TST-0001")
    assert product is not None
    product.active = False
    db_session.commit()

    with pytest.raises(checkout.CartNotPurchasableError) as error:
        checkout.create_preview(db_session, SESSION)

    assert error.value.code == "PRODUCT_INACTIVE"
