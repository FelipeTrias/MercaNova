"""Tests de las tools de compra (get_price_and_stock, add_to_cart, view_cart) sin el loop y con FakeLLM."""

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.tools import build_registry, default_tools
from app.assistant.tools.base import ToolContext, ToolRegistry
from app.assistant.tools.commerce_tools import CART_MODEL_FIELDS, PRICE_STOCK_MODEL_FIELDS, TOOLS
from app.services import cart, chat_history, inventory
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


def test_chat_rechaza_excesos_y_agrega_una_unidad_en_el_seguimiento(db_session: Session) -> None:
    make_product(db_session, "MN-HDP-0025", name="Nimbus Sound 805", stock={"WH-1": 4})
    make_product(db_session, "MN-HDP-0023", name="Vanta Sound 414", stock={"WH-1": 5})
    chat_history.save_assistant_message(
        db_session, SESSION, "Comparé las dos opciones.", "run_compare",
        {"compare_product_ids": ["MN-HDP-0025", "MN-HDP-0023"]},
    )
    llm = FakeLLM([])
    agent = ShoppingAgent(llm, build_registry(TOOLS), AgentConfig(), sleep=lambda _s: None)

    over_limit = agent.run_turn(db_session, SESSION, "Quiero agregar 40 unidades de Nimbus Sound 805 al carrito")
    assert not over_limit.cart_updated and over_limit.tools_used == []
    assert "entre 1 y 20" in over_limit.message
    assert not cart.get_cart(db_session, SESSION).items

    over_stock = agent.run_turn(db_session, SESSION, "Agregalo al carrito, 5 unidades")
    assert not over_stock.cart_updated
    assert over_stock.tools_used == ["add_to_cart", "get_price_and_stock"]
    assert "4 unidades disponibles" in over_stock.message
    assert not cart.get_cart(db_session, SESSION).items

    result = agent.run_turn(db_session, SESSION, "agregalo al carrito")
    assert result.tools_used == ["add_to_cart"] and result.cart_updated and not result.fallback
    assert result.message == "Agregué 1 unidad de Nimbus Sound 805 al carrito."
    assert [(item.product_id, item.quantity) for item in cart.get_cart(db_session, SESSION).items] == [("MN-HDP-0025", 1)]
    assert llm.calls == []


def test_chat_interpreta_ordinal_y_erratas_sin_duplicar_el_agregado(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, "MN-HDP-0025", name="Nimbus Sound 805", stock={"WH-1": 4})
    make_product(db_session, "MN-HDP-0026", name="Orbit Sound 386", stock={"WH-1": 4})
    chat_history.save_assistant_message(
        db_session, SESSION, "Comparé las dos opciones.", "run_compare",
        {"compare_product_ids": ["MN-HDP-0025", "MN-HDP-0026"]},
    )
    agent = ShoppingAgent(FakeLLM([]), registry)

    rejected = agent.run_turn(db_session, SESSION, "Agrega 40 unidades al carrito del primero")
    typo = agent.run_turn(db_session, SESSION, "Nimbus sound 8005")
    assert not rejected.cart_updated and not rejected.needs_clarification
    assert not typo.cart_updated and "Nimbus Sound 805" in typo.message
    assert all("entre 1 y 20" in result.message for result in (rejected, typo))
    assert cart.get_cart(db_session, SESSION).total_items == 0

    added = agent.run_turn(db_session, SESSION, "agrega el nimbus sound 805 al carriot")
    repeated = agent.run_turn(db_session, SESSION, "nimbus sound 805")
    assert added.cart_updated and added.tools_used == ["add_to_cart"]
    assert not repeated.cart_updated and "turno anterior" in repeated.message
    assert [(item.product_id, item.quantity) for item in cart.get_cart(db_session, SESSION).items] == [("MN-HDP-0025", 1)]


@pytest.mark.parametrize("reply, selected", [("Omega Nova 609", "MN-TST-0002"), ("el segundo", "MN-TST-0002"), ("Alpha Air 102", "MN-TST-0001")])
def test_chat_retoma_la_cantidad_y_las_opciones_al_aclarar_el_producto(
    db_session: Session, registry: ToolRegistry, reply: str, selected: str,
) -> None:
    make_product(db_session, "MN-TST-0001", name="Alpha Air 102", stock={"WH-1": 4})
    make_product(db_session, "MN-TST-0002", name="Omega Nova 609", stock={"WH-1": 4})
    chat_history.save_assistant_message(
        db_session, SESSION, "Te muestro dos opciones.", "run_search",
        {"recommended_product_ids": ["MN-TST-0001", "MN-TST-0002"]},
    )
    agent = ShoppingAgent(FakeLLM([]), registry)

    assert agent.run_turn(db_session, SESSION, "Agregá 2 unidades al carrito.").needs_clarification
    assert not cart.get_cart(db_session, SESSION).items
    assert agent.run_turn(db_session, SESSION, reply).cart_updated
    assert [(item.product_id, item.quantity) for item in cart.get_cart(db_session, SESSION).items] == [(selected, 2)]


def test_chat_exige_confirmacion_antes_de_agregar_un_nombre_parecido(db_session: Session, registry: ToolRegistry) -> None:
    make_product(db_session, "MN-TST-0002", name="Omega Nova 609", stock={"WH-1": 4})
    agent = ShoppingAgent(FakeLLM([]), registry)

    suggested = agent.run_turn(db_session, SESSION, "Agregá 3 unidades de Omega Nova 6009 al carrito")
    assert suggested.needs_clarification and not suggested.cart_updated
    assert "¿Te referís a Omega Nova 609?" in suggested.message
    assert not cart.get_cart(db_session, SESSION).items

    assert agent.run_turn(db_session, SESSION, "Sí, por favor").cart_updated
    assert [(item.product_id, item.quantity) for item in cart.get_cart(db_session, SESSION).items] == [("MN-TST-0002", 3)]


@pytest.mark.parametrize("message, product_id, quantity", [
    ("Agregame al carrito dos unidades del segundo.", "MN-TST-0002", 2),
    ("Sumá el Omega 609 al carrito", "MN-TST-0002", 1),
    ("Sumá el Omega 609 al carritoo", "MN-TST-0002", 1),
    ("¿Podrías poner 3 MN-TST-0001 en mi carrito?", "MN-TST-0001", 3),
    ("Quiero que me agregues una unidad del Alpha Air 102.", "MN-TST-0001", 1),
    ("Quiero comprar los Omega Nova 609 (MN-TST-0002), agregalos.", "MN-TST-0002", 1),
    ("Agregalo al carrito", None, 0),
    ("Agregá al carrito uno de cada uno", None, 0),
    ("Agregá 1,5 unidades de Omega Nova 609 al carrito", None, 0),
    ("Agregá Omega Nova 609 si cuesta menos de 100", None, 0),
    ("Agregá Omega Nova 609 y Alpha Air 102", None, 0),
])
def test_chat_exige_producto_y_cantidad_inequivocos(
    db_session: Session, registry: ToolRegistry, message: str, product_id: str | None, quantity: int,
) -> None:
    make_product(db_session, "MN-TST-0001", name="Alpha Air 102", stock={"WH-1": 4})
    make_product(db_session, "MN-TST-0002", name="Omega Nova 609", stock={"WH-1": 4})
    chat_history.save_assistant_message(
        db_session, SESSION, "Te muestro dos opciones.", "run_search",
        {"recommended_product_ids": ["MN-TST-0001", "MN-TST-0002"]},
    )
    agent = ShoppingAgent(FakeLLM([]), registry)

    result = agent.run_turn(db_session, SESSION, message)

    assert result.cart_updated is (product_id is not None)
    assert result.needs_clarification is (product_id is None)
    expected = [(product_id, quantity)] if product_id else []
    assert [(item.product_id, item.quantity) for item in cart.get_cart(db_session, SESSION).items] == expected
