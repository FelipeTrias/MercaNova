"""Tests de las restricciones de la base y de las reglas compartidas de stock y dinero."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import CartItem, InventoryItem
from app.services.stock_rules import from_cents, stock_status, to_cents
from tests.factories import NOW, make_product


@pytest.mark.parametrize(("available", "expected"), [(0, "out_of_stock"), (1, "low_stock"), (2, "low_stock"), (3, "in_stock"), (40, "in_stock")])
def test_stock_status_sigue_la_regla_del_dataset(available: int, expected: str) -> None:
    assert stock_status(available) == expected


def test_stock_status_rechaza_cantidad_negativa() -> None:
    with pytest.raises(ValueError):
        stock_status(-1)


@pytest.mark.parametrize(("amount", "cents"), [(468.62, 46862), (29.18, 2918), (0.1 + 0.2, 30), (2018.535, 201854)])
def test_to_cents_no_arrastra_errores_de_punto_flotante(amount: float, cents: int) -> None:
    assert to_cents(amount) == cents
    assert from_cents(46862) == 468.62


def test_inventario_rechaza_romper_el_invariante(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 3})
    item = db_session.get(InventoryItem, ("MN-TST-0001", "WH-1"))
    assert item is not None

    item.available_qty = 10  # on_hand sigue en 3
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_inventario_rechaza_stock_negativo(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 1})
    item = db_session.get(InventoryItem, ("MN-TST-0001", "WH-1"))
    assert item is not None

    item.available_qty -= 2
    item.on_hand_qty -= 2
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_foreign_keys_activas_impiden_items_de_productos_inexistentes(db_session: Session) -> None:
    from app.db.models import Cart

    db_session.add(Cart(session_id="session-0001", created_at=NOW, updated_at=NOW))
    db_session.add(CartItem(session_id="session-0001", product_id="MN-XXX-9999", quantity=1, added_at=NOW))

    with pytest.raises(IntegrityError):
        db_session.flush()
