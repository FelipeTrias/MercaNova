"""Tests de services/orders.py: transacción, idempotencia, precio cambiado, vencimiento y rollback (CL-07 a CL-10)."""

from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import CartItem, CheckoutPreview, InventoryItem, Order, Price
from app.schemas.commerce import CreateOrderRequest
from app.services import cart, checkout, inventory, orders
from tests.factories import make_product, make_warehouse

SESSION = "session-orders-01"


def _request(token: str, *, session_id: str = SESSION, pickup: str | None = None) -> CreateOrderRequest:
    fulfillment = {"type": "pickup", "warehouse_id": pickup} if pickup else {"type": "shipping", "address": "Av. Italia 1234, Montevideo"}
    return CreateOrderRequest.model_validate(
        {"session_id": session_id, "confirmation_token": token, "customer": {"name": "Ana Pérez", "email": "ana@example.com"}, "fulfillment": fulfillment}
    )


def _available(db: Session, product_id: str = "MN-TST-0001") -> int:
    db.expire_all()
    return int(db.scalar(select(func.sum(InventoryItem.available_qty)).where(InventoryItem.product_id == product_id)) or 0)


def _cart_with(db: Session, quantity: int = 2, **product: object) -> str:
    make_product(db, **product)  # type: ignore[arg-type]
    cart.add_item(db, SESSION, "MN-TST-0001", quantity)
    return checkout.create_preview(db, SESSION).confirmation_token


def test_create_order_descuenta_stock_crea_la_orden_y_vacia_el_carrito(db_session: Session) -> None:
    token = _cart_with(db_session, 2, price=149.9, stock={"WH-1": 3, "WH-2": 1})

    result = orders.create_order(db_session, _request(token))

    assert result.created
    order = result.order
    assert order.order_number == "MN-ORD-000001" and order.status == "confirmed"
    assert order.total == pytest.approx(299.8) and order.items[0].unit_price == 149.9
    assert order.fulfillment_type == "shipping" and order.shipping_address == "Av. Italia 1234, Montevideo"
    assert "email" not in order.model_dump() and order.customer_name == "Ana Pérez"
    assert _available(db_session) == 2
    assert db_session.scalars(select(CartItem)).all() == []
    assert db_session.get(CheckoutPreview, token).used_at is not None  # type: ignore[union-attr]


def test_token_repetido_devuelve_la_misma_orden_sin_descontar_dos_veces(db_session: Session) -> None:
    token = _cart_with(db_session, 1, stock={"WH-1": 5})

    first = orders.create_order(db_session, _request(token))
    second = orders.create_order(db_session, _request(token))

    assert first.created and not second.created
    assert second.order == first.order
    assert db_session.scalar(select(func.count(Order.id))) == 1
    assert _available(db_session) == 4


def test_precio_cambiado_devuelve_preview_outdated_con_resumen_nuevo(db_session: Session) -> None:
    token = _cart_with(db_session, 1, price=100.0)
    price = db_session.get(Price, "MN-TST-0001")
    assert price is not None
    price.current_price_cents = 12000
    db_session.commit()

    with pytest.raises(orders.PreviewOutdatedError) as error:
        orders.create_order(db_session, _request(token))

    new_preview = error.value.data["preview"]
    assert error.value.status_code == 409 and new_preview["total"] == 120.0
    assert new_preview["confirmation_token"] != token
    assert db_session.scalar(select(func.count(Order.id))) == 0 and _available(db_session) == 5
    assert orders.create_order(db_session, _request(new_preview["confirmation_token"])).order.total == 120.0


def test_stock_insuficiente_al_confirmar_no_crea_la_orden(db_session: Session) -> None:
    token = _cart_with(db_session, 3, stock={"WH-1": 3})
    row = db_session.scalars(select(InventoryItem)).one()
    row.available_qty = row.on_hand_qty = 1
    db_session.commit()

    with pytest.raises(checkout.CartNotPurchasableError) as error:
        orders.create_order(db_session, _request(token))

    assert error.value.code == "INSUFFICIENT_STOCK"
    assert db_session.scalar(select(func.count(Order.id))) == 0


def test_token_vencido_es_410(db_session: Session) -> None:
    token = _cart_with(db_session)
    expires_at = db_session.get(CheckoutPreview, token).expires_at  # type: ignore[union-attr]

    with pytest.raises(orders.PreviewExpiredError) as error:
        orders.create_order(db_session, _request(token), now=expires_at + timedelta(seconds=1))

    assert (error.value.status_code, error.value.code) == (410, "PREVIEW_EXPIRED")


def test_token_inexistente_o_de_otra_sesion_es_404(db_session: Session) -> None:
    token = _cart_with(db_session)

    with pytest.raises(orders.OrderNotFoundError):
        orders.create_order(db_session, _request("no-existe"))
    with pytest.raises(orders.OrderNotFoundError):
        orders.create_order(db_session, _request(token, session_id="otra-sesion-01"))


def test_falla_a_mitad_de_la_compra_hace_rollback_completo(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    make_product(db_session, "MN-TST-0001", stock={"WH-1": 5})
    make_product(db_session, "MN-TST-0002", stock={"WH-1": 5})
    cart.add_item(db_session, SESSION, "MN-TST-0001", 2)
    cart.add_item(db_session, SESSION, "MN-TST-0002", 2)
    token = checkout.create_preview(db_session, SESSION).confirmation_token
    real_deduct = inventory.deduct_stock

    def deduct_then_fail(db: Session, product_id: str, quantity: int, **kwargs: object) -> dict[str, int]:
        if product_id == "MN-TST-0002":
            raise RuntimeError("falla simulada a mitad de la compra")
        return real_deduct(db, product_id, quantity, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(inventory, "deduct_stock", deduct_then_fail)

    with pytest.raises(RuntimeError):
        orders.create_order(db_session, _request(token))

    assert _available(db_session, "MN-TST-0001") == 5  # el primer descuento se deshizo
    assert db_session.scalar(select(func.count(Order.id))) == 0
    assert len(db_session.scalars(select(CartItem)).all()) == 2
    assert db_session.get(CheckoutPreview, token).used_at is None  # type: ignore[union-attr]
    monkeypatch.setattr(inventory, "deduct_stock", real_deduct)
    assert orders.create_order(db_session, _request(token)).created  # el token sigue sirviendo


def test_retiro_descuenta_del_deposito_elegido(db_session: Session) -> None:
    token = _cart_with(db_session, 2, stock={"WH-1": 2, "WH-2": 9})

    order = orders.create_order(db_session, _request(token, pickup="WH-1")).order

    assert order.fulfillment_type == "pickup" and order.pickup_warehouse_id == "WH-1" and order.shipping_address is None
    db_session.expire_all()
    assert db_session.get(InventoryItem, ("MN-TST-0001", "WH-1")).available_qty == 0  # type: ignore[union-attr]


def test_retiro_en_deposito_sin_pickup_es_400(db_session: Session) -> None:
    make_warehouse(db_session, "WH-9", pickup_enabled=False)
    token = _cart_with(db_session)

    with pytest.raises(orders.OrderError):
        orders.create_order(db_session, _request(token, pickup="WH-9"))
    assert _available(db_session) == 5


def test_historial_y_detalle_por_sesion(db_session: Session) -> None:
    token = _cart_with(db_session, 2)
    number = orders.create_order(db_session, _request(token)).order.order_number

    summaries = orders.list_orders(db_session, SESSION)

    assert [(s.order_number, s.item_count, s.total) for s in summaries] == [(number, 2, 200.0)]
    assert orders.get_order(db_session, SESSION, number).order_number == number
    assert orders.list_orders(db_session, "otra-sesion-01") == []
    with pytest.raises(orders.OrderNotFoundError):
        orders.get_order(db_session, "otra-sesion-01", number)


def test_doble_clic_que_confirma_durante_la_revalidacion_devuelve_la_misma_orden(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    token = _cart_with(db_session, 1, stock={"WH-1": 5})
    real_revalidate = orders._revalidate

    def confirm_in_other_request_then_revalidate(db: Session, preview: CheckoutPreview) -> list:
        monkeypatch.setattr(orders, "_revalidate", real_revalidate)
        orders.create_order(db, _request(token))  # el "otro request" confirma justo antes de que éste revalide
        return real_revalidate(db, preview)  # el carrito ya está vacío → EMPTY_CART

    monkeypatch.setattr(orders, "_revalidate", confirm_in_other_request_then_revalidate)

    result = orders.create_order(db_session, _request(token))

    assert not result.created and result.order.order_number == "MN-ORD-000001"
    assert db_session.scalar(select(func.count(Order.id))) == 1 and _available(db_session) == 4
