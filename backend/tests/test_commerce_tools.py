"""Tests de las tools de compra (get_price_and_stock, add_to_cart, view_cart) sin el loop y con FakeLLM."""

import json

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.tools import build_registry, default_tools
from app.assistant.tools.base import ToolContext, ToolRegistry
from app.assistant.tools.commerce_tools import CART_MODEL_FIELDS, PRICE_STOCK_MODEL_FIELDS, TOOLS
from app.services import cart, inventory
from tests.factories import make_product
from tests.fakes import FakeLLM

SESSION = "session-commerce-tools-01"


@pytest.fixture
def registry() -> ToolRegistry:
    return build_registry(TOOLS)


def _ctx(db: Session, role: str = "customer") -> ToolContext:
    return ToolContext(db=db, session_id=SESSION, run_id="run_test", role=role)  # type: ignore[arg-type]


def test_tools_de_compra_registradas_con_minimo_privilegio() -> None:
    specs = {spec.name: spec for spec in default_tools()}

    assert {"get_price_and_stock", "add_to_cart", "view_cart"} <= set(specs)
    assert not any("order" in name or "checkout" in name for name in specs)  # D-12: nunca crear órdenes
    assert specs["get_price_and_stock"].read_only and specs["view_cart"].read_only
    assert not specs["add_to_cart"].read_only
    assert specs["get_price_and_stock"].model_fields == PRICE_STOCK_MODEL_FIELDS
    assert specs["add_to_cart"].model_fields == CART_MODEL_FIELDS
    assert all(spec.allowed_roles == frozenset({"customer"}) for spec in TOOLS)


def test_get_price_and_stock_lee_la_base(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, price=149.9, list_price=199.9, stock={"WH-1": 2})

    result = registry.execute("get_price_and_stock", {"product_id": "MN-TST-0001"}, _ctx(db_session))

    assert result.ok
    assert result.data == {
        "product_id": "MN-TST-0001", "name": "Test Product", "active": True, "current_price": 149.9, "list_price": 199.9,
        "available": 2, "stock_status": "low_stock", "stock_verified": True,
    }  # fmt: skip


def test_get_price_and_stock_sin_stock_verificado_devuelve_el_precio(db_session: Session, registry: ToolRegistry, monkeypatch: pytest.MonkeyPatch) -> None:
    make_product(db_session, price=99.0)

    def broken(*_args: object, **_kwargs: object) -> dict[str, int]:
        raise OperationalError("SELECT", {}, Exception("disco"))

    monkeypatch.setattr(inventory, "available_by_product", broken)

    result = registry.execute("get_price_and_stock", {"product_id": "MN-TST-0001"}, _ctx(db_session))

    assert result.ok and result.data is not None
    assert result.data["current_price"] == 99.0 and result.data["stock_verified"] is False and result.data["available"] is None
    assert "No se pudo verificar el stock" in result.data["message"]


def test_get_price_and_stock_inactivo_avisa_que_no_se_vende(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, active=False)

    result = registry.execute("get_price_and_stock", {"product_id": "MN-TST-0001"}, _ctx(db_session))

    assert result.ok and result.data is not None and result.data["active"] is False and "no está a la venta" in result.data["message"]


def test_get_price_and_stock_inexistente_vuelve_como_error(db_session: Session, registry: ToolRegistry) -> None:
    result = registry.execute("get_price_and_stock", {"product_id": "MN-TST-0999"}, _ctx(db_session))

    assert not result.ok and result.error_code == "NOT_FOUND"


def test_add_to_cart_agrega_al_carrito_de_la_sesion(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, price=50.0, stock={"WH-1": 5})

    result = registry.execute("add_to_cart", {"product_id": "MN-TST-0001", "quantity": 2}, _ctx(db_session))

    assert result.ok and result.data is not None
    assert result.data["added"] == {"product_id": "MN-TST-0001", "name": "Test Product", "quantity": 2, "quantity_in_cart": 2}
    assert result.data["cart"]["total"] == 100.0
    assert cart.get_cart(db_session, SESSION).total_items == 2


def test_add_to_cart_sin_stock_vuelve_como_error_y_no_cambia_el_carrito(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, stock={"WH-1": 1})

    result = registry.execute("add_to_cart", {"product_id": "MN-TST-0001", "quantity": 3}, _ctx(db_session))

    assert not result.ok and result.error_code == "INSUFFICIENT_STOCK" and "Solo hay 1" in (result.error or "")
    assert cart.get_cart(db_session, SESSION).items == []


@pytest.mark.parametrize(
    "args",
    [{"product_id": "MN-TST-0001", "quantity": 0}, {"product_id": "MN-TST-0001", "quantity": 21}, {"product_id": "mouse"}, {"product_id": "MN-TST-0001", "price": 1}],
)
def test_add_to_cart_argumentos_invalidos(db_session: Session, registry: ToolRegistry, args: dict) -> None:
    result = registry.execute("add_to_cart", args, _ctx(db_session))

    assert not result.ok and result.error_code == "INVALID_ARGUMENTS"


def test_rol_no_permitido(db_session: Session, registry: ToolRegistry) -> None:
    result = registry.execute("view_cart", {}, _ctx(db_session, role="admin"))

    assert not result.ok and result.error_code == "FORBIDDEN_TOOL"


def test_view_cart_vacio_y_con_items(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, price=10.0)

    empty = registry.execute("view_cart", {}, _ctx(db_session))
    cart.add_item(db_session, SESSION, "MN-TST-0001", 3)
    full = registry.execute("view_cart", {}, _ctx(db_session))

    assert empty.data == {"cart": {"items": [], "total_items": 0, "total": 0.0, "message": "El carrito está vacío."}}
    assert full.data is not None and full.data["cart"]["total"] == 30.0


def test_turno_del_agente_consulta_precio_y_agrega_al_carrito(db_session: Session) -> None:
    make_product(db_session, "MN-HEA-0003", name="Aether Calm ANC", price=179.9, stock={"WH-1": 4})
    final = json.dumps(
        {"intent": "inform", "message": "Agregué los Aether Calm ANC (USD 179.90) al carrito.", "recommended_product_ids": ["MN-HEA-0003"]},
        ensure_ascii=False,
    )
    llm = FakeLLM(
        [
            FakeLLM.tool_call("get_price_and_stock", {"product_id": "MN-HEA-0003"}, call_id="c1"),
            FakeLLM.tool_call("add_to_cart", {"product_id": "MN-HEA-0003"}, call_id="c2"),
            FakeLLM.final(final),
        ]
    )
    agent = ShoppingAgent(llm, build_registry(TOOLS), AgentConfig(), sleep=lambda _s: None)

    result = agent.run_turn(db_session, SESSION, "Agregame los Aether Calm ANC al carrito")

    assert result.tools_used == ["get_price_and_stock", "add_to_cart"]
    assert result.cart_updated and not result.fallback
    assert cart.get_cart(db_session, SESSION).items[0].product_id == "MN-HEA-0003"
