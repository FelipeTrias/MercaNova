"""Tests de services/inventory.py: precio y stock actuales y descuento por depósitos (D-13)."""

from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.models import InventoryItem
from app.services import inventory
from tests.factories import make_product

NOW = datetime(2026, 12, 4, 10, 0, 0)


def _rows(db: Session, product_id: str) -> dict[str, InventoryItem]:
    return {row.warehouse_id: row for row in db.scalars(select(InventoryItem).where(InventoryItem.product_id == product_id))}


def test_get_product_stock_suma_los_depositos(db_session: Session) -> None:
    make_product(db_session, price=149.9, list_price=199.9, stock={"WH-1": 2, "WH-2": 3})

    stock = inventory.get_product_stock(db_session, "MN-TST-0001")

    assert stock.available == 5 and stock.stock_status == "in_stock" and stock.stock_verified
    assert stock.current_price_cents == 14990 and stock.list_price_cents == 19990


def test_get_product_stock_inexistente_es_404(db_session: Session) -> None:
    with pytest.raises(inventory.ProductUnavailableError):
        inventory.get_product_stock(db_session, "MN-TST-0999")


def test_get_product_stock_tolera_falla_de_stock_con_fallback(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    make_product(db_session)

    def broken(*_args: object, **_kwargs: object) -> dict[str, int]:
        raise OperationalError("SELECT", {}, Exception("disco"))

    monkeypatch.setattr(inventory, "available_by_product", broken)

    stock = inventory.get_product_stock(db_session, "MN-TST-0001", tolerate_stock_error=True)

    assert stock.available is None and not stock.stock_verified and stock.current_price_cents == 10000


def test_envio_descuenta_primero_del_deposito_con_mas_stock(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 2, "WH-2": 4, "WH-3": 1}, reserved={"WH-2": 1})

    taken = inventory.deduct_stock(db_session, "MN-TST-0001", 5, now=NOW)

    assert taken == {"WH-2": 4, "WH-1": 1}
    rows = _rows(db_session, "MN-TST-0001")
    assert (rows["WH-2"].on_hand_qty, rows["WH-2"].reserved_qty, rows["WH-2"].available_qty) == (1, 1, 0)
    assert rows["WH-2"].inventory_status == "Out of stock"
    assert (rows["WH-1"].available_qty, rows["WH-1"].inventory_status) == (1, "Low stock")
    assert rows["WH-3"].available_qty == 1  # no se tocó


def test_retiro_descuenta_primero_del_deposito_elegido(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 2, "WH-2": 6})

    taken = inventory.deduct_stock(db_session, "MN-TST-0001", 3, now=NOW, preferred_warehouse_id="WH-1")

    assert taken == {"WH-1": 2, "WH-2": 1}


def test_deduct_stock_insuficiente_lanza_409(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 1, "WH-2": 1})

    with pytest.raises(inventory.InsufficientStockError) as error:
        inventory.deduct_stock(db_session, "MN-TST-0001", 3, now=NOW)

    assert error.value.status_code == 409 and error.value.data["available"] == 2


def test_update_condicional_no_deja_stock_negativo(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 1})

    with pytest.raises(inventory.InsufficientStockError):
        inventory._conditional_decrement(db_session, "MN-TST-0001", "WH-1", 2, NOW)

    assert _rows(db_session, "MN-TST-0001")["WH-1"].available_qty == 1


def test_deduct_stock_rechaza_cantidad_no_positiva(db_session: Session) -> None:
    with pytest.raises(ValueError):
        inventory.deduct_stock(db_session, "MN-TST-0001", 0, now=NOW)
