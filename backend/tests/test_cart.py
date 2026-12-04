"""Tests de services/cart.py: suma y fija cantidad, tope 1–20, stock e inactivos (CL-02, CL-03, CL-04)."""

import pytest
from sqlalchemy.orm import Session

from app.services import cart
from app.services.inventory import InsufficientStockError, ProductUnavailableError
from tests.factories import make_product

SESSION = "session-cart-01"


def test_get_cart_vacio_si_no_existe(db_session: Session) -> None:
    result = cart.get_cart(db_session, SESSION)

    assert result.items == [] and result.total == 0 and result.total_items == 0


def test_add_item_suma_y_calcula_totales_con_precio_actual(db_session: Session) -> None:
    make_product(db_session, price=149.9, stock={"WH-1": 5})

    cart.add_item(db_session, SESSION, "MN-TST-0001", 1)
    result = cart.add_item(db_session, SESSION, "MN-TST-0001", 2)

    assert [(i.product_id, i.quantity) for i in result.items] == [("MN-TST-0001", 3)]
    assert result.items[0].line_total == pytest.approx(449.7)
    assert result.total == pytest.approx(449.7) and result.total_items == 3
    assert result.items[0].available == 5 and result.items[0].stock_status == "in_stock"


def test_add_item_rechaza_cantidad_mayor_al_stock_y_no_cambia_el_carrito(db_session: Session) -> None:
    make_product(db_session, name="Flux Vision 24", stock={"WH-1": 2})
    cart.add_item(db_session, SESSION, "MN-TST-0001", 2)

    with pytest.raises(InsufficientStockError) as error:
        cart.add_item(db_session, SESSION, "MN-TST-0001", 1)

    assert "Solo hay 2 unidades disponibles de Flux Vision 24" in error.value.message
    assert error.value.data == {"product_id": "MN-TST-0001", "available": 2, "requested": 3}
    assert cart.get_cart(db_session, SESSION).items[0].quantity == 2


def test_add_item_sin_stock_dice_que_no_hay(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 0})

    with pytest.raises(InsufficientStockError, match="no tiene stock"):
        cart.add_item(db_session, SESSION, "MN-TST-0001")


def test_add_item_producto_inactivo_es_409_product_inactive(db_session: Session) -> None:
    make_product(db_session, active=False)

    with pytest.raises(cart.ProductInactiveError) as error:
        cart.add_item(db_session, SESSION, "MN-TST-0001")

    assert (error.value.status_code, error.value.code) == (409, "PRODUCT_INACTIVE")


def test_add_item_producto_inexistente_es_404(db_session: Session) -> None:
    with pytest.raises(ProductUnavailableError):
        cart.add_item(db_session, SESSION, "MN-TST-0999")


def test_add_item_respeta_el_tope_de_20_por_linea(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 50})
    cart.add_item(db_session, SESSION, "MN-TST-0001", 15)

    with pytest.raises(cart.CartError) as error:
        cart.add_item(db_session, SESSION, "MN-TST-0001", 6)

    assert error.value.code == "QUANTITY_LIMIT" and error.value.status_code == 400


@pytest.mark.parametrize("quantity", [0, -1, 21])
def test_cantidades_fuera_de_rango(db_session: Session, quantity: int) -> None:
    make_product(db_session)

    with pytest.raises(cart.CartError):
        cart.add_item(db_session, SESSION, "MN-TST-0001", quantity)


def test_set_item_quantity_fija_la_cantidad_validando_stock(db_session: Session) -> None:
    make_product(db_session, stock={"WH-1": 4})
    cart.add_item(db_session, SESSION, "MN-TST-0001", 3)

    assert cart.set_item_quantity(db_session, SESSION, "MN-TST-0001", 1).items[0].quantity == 1
    with pytest.raises(InsufficientStockError):
        cart.set_item_quantity(db_session, SESSION, "MN-TST-0001", 5)


def test_set_item_quantity_de_producto_que_no_esta_es_404(db_session: Session) -> None:
    make_product(db_session)

    with pytest.raises(cart.CartItemNotFoundError):
        cart.set_item_quantity(db_session, SESSION, "MN-TST-0001", 1)


def test_remove_y_clear(db_session: Session) -> None:
    make_product(db_session, "MN-TST-0001")
    make_product(db_session, "MN-TST-0002")
    cart.add_item(db_session, SESSION, "MN-TST-0001")
    cart.add_item(db_session, SESSION, "MN-TST-0002")

    assert [i.product_id for i in cart.remove_item(db_session, SESSION, "MN-TST-0001").items] == ["MN-TST-0002"]
    assert cart.clear_cart(db_session, SESSION).items == []
    with pytest.raises(cart.CartItemNotFoundError):
        cart.remove_item(db_session, SESSION, "MN-TST-0001")


def test_los_carritos_son_por_sesion(db_session: Session) -> None:
    make_product(db_session)
    cart.add_item(db_session, SESSION, "MN-TST-0001")

    assert cart.get_cart(db_session, "otra-sesion-01").items == []
