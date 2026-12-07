"""Tests de las tools de catálogo (search_products, get_product_details): registro, ejecución y turno del agente."""

import json
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.context import compact_tool_result
from app.assistant.tools import build_registry, default_tools
from app.assistant.tools.base import ToolContext, ToolRegistry
from app.assistant.tools.catalog_tools import DETAIL_MODEL_FIELDS, SEARCH_MODEL_FIELDS, make_catalog_tools
from app.rag.ingest import ingest_catalog
from tests.catalog_data import seed_small_catalog
from tests.fakes import FakeLLM
from tests.rag_fakes import memory_index

SESSION = "session-tools-1"


@pytest.fixture
def db(db_session: Session) -> Session:
    seed_small_catalog(db_session)
    return db_session


@pytest.fixture
def registry(db: Session) -> ToolRegistry:
    index = memory_index()
    ingest_catalog(db, index)
    return build_registry(make_catalog_tools(lambda: index))


def _ctx(db: Session, role: str = "customer") -> ToolContext:
    return ToolContext(db=db, session_id=SESSION, run_id="run_test", role=role)  # type: ignore[arg-type]


def test_registro_por_defecto_tiene_las_tools_reales_de_catalogo() -> None:
    names = build_registry().names

    assert names[:2] == ["search_products", "get_product_details"]
    assert all(spec.read_only for spec in default_tools() if spec.name in {"search_products", "get_product_details"})


def test_cada_tool_declara_sus_campos_para_el_modelo() -> None:
    specs = {spec.name: spec for spec in default_tools()}

    assert specs["search_products"].model_fields == SEARCH_MODEL_FIELDS
    assert specs["get_product_details"].model_fields == DETAIL_MODEL_FIELDS
    assert "specs" in DETAIL_MODEL_FIELDS and "specs" not in SEARCH_MODEL_FIELDS


def test_search_products_devuelve_productos_reales_filtrados(db: Session, registry: ToolRegistry) -> None:
    result = registry.execute("search_products", {"query": "headphones for office calls", "max_price": 200}, _ctx(db))

    assert result.ok, result.error
    products = result.data["products"]  # type: ignore[index]
    assert products[0]["product_id"] == "MN-HEA-0001"
    assert products[0]["current_price"] == 150.0
    assert products[0]["not_recommended_for"] == ["gaming"]
    assert len(products) <= 5
    assert result.data["semantic"] is False  # type: ignore[index]


def test_search_products_sin_resultados_avisa_al_modelo(db: Session, registry: ToolRegistry) -> None:
    result = registry.execute("search_products", {"query": "monitor", "max_price": 1}, _ctx(db))

    assert result.ok
    assert result.data["products"] == []  # type: ignore[index]
    assert "No encontré productos" in result.data["message"]  # type: ignore[index]


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "max_price": -5}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "max_price": 1e40}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "min_price": float("inf")}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "color": "red"}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "category": "Auriculares"}, "DOMAIN_ERROR"),
        ({"query": "headphones", "sort": "cheapest"}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "exclude_brands": ["A", "B", "C", "D", "E", "F"]}, "INVALID_ARGUMENTS"),
        ({"query": "headphones", "exclude_brands": ["Sony"]}, "DOMAIN_ERROR"),
    ],
)
def test_search_products_errores_vuelven_como_tool_result(db: Session, registry: ToolRegistry, arguments: dict[str, Any], code: str) -> None:
    result = registry.execute("search_products", arguments, _ctx(db))

    assert result.ok is False
    assert result.error_code == code
    assert result.error


def test_get_product_details_devuelve_specs_y_no_stock_por_deposito(db: Session, registry: ToolRegistry) -> None:
    result = registry.execute("get_product_details", {"product_id": "MN-MON-0001"}, _ctx(db))

    assert result.ok
    assert result.data["specs"][0]["value"] == "24 in"  # type: ignore[index]
    assert "stock_by_warehouse" not in result.data  # type: ignore[operator]


@pytest.mark.parametrize(
    ("arguments", "code"),
    [({"product_id": "MN-XXX-9999"}, "NOT_FOUND"), ({"product_id": "auriculares"}, "INVALID_ARGUMENTS")],
)
def test_get_product_details_errores(db: Session, registry: ToolRegistry, arguments: dict[str, Any], code: str) -> None:
    result = registry.execute("get_product_details", arguments, _ctx(db))

    assert result.ok is False
    assert result.error_code == code


def test_search_products_excluye_marcas_ordena_por_precio_y_muestra_la_categoria(db: Session, registry: ToolRegistry) -> None:
    result = registry.execute("search_products", {"query": "headphones", "exclude_brands": ["Aether"], "sort": "price_asc"}, _ctx(db))

    assert result.ok, result.error
    products = result.data["products"]  # type: ignore[index]
    assert [p["product_id"] for p in products] == ["MN-HEA-0003", "MN-HEA-0002"]
    assert "category" in SEARCH_MODEL_FIELDS  # el modelo ve si le volvió un mouse cuando pidió monitores


def test_turno_del_agente_con_marca_excluida(db: Session, registry: ToolRegistry) -> None:
    final = json.dumps(
        {"intent": "recommend", "message": "Te recomiendo los Blaster Gaming Headphones, que no son de Aether.", "recommended_product_ids": ["MN-HEA-0002"]},
        ensure_ascii=False,
    )
    llm = FakeLLM(
        [
            FakeLLM.tool_call("search_products", {"query": "headphones", "exclude_brands": ["Aether"]}),
            FakeLLM.final("LISTO"),
            FakeLLM.final(final),
        ]
    )
    agent = ShoppingAgent(llm, registry, AgentConfig(), sleep=lambda _s: None)

    result = agent.run_turn(db, SESSION, "Quiero auriculares, pero no de Aether")

    assert result.fallback is False
    assert result.recommended_product_ids == ["MN-HEA-0002"]
    tool_messages = [m for m in llm.calls[1]["messages"] if m.role == "tool"]
    products = json.loads(tool_messages[0].content)["result"]["products"]
    assert all(p["brand"] != "Aether" for p in products)


def test_rol_sin_permiso_no_puede_usar_las_tools(db: Session, registry: ToolRegistry) -> None:
    result = registry.execute("search_products", {"query": "headphones"}, _ctx(db, role="admin"))

    assert result.error_code == "FORBIDDEN_TOOL"


def test_turno_del_agente_con_las_tools_reales(db: Session, registry: ToolRegistry) -> None:
    final = json.dumps(
        {"intent": "recommend", "message": "Te recomiendo los Calm Office Headphones: son para llamadas de oficina.", "recommended_product_ids": ["MN-HEA-0001"]},
        ensure_ascii=False,
    )
    llm = FakeLLM(
        [
            FakeLLM.tool_call("search_products", {"query": "headphones for office calls", "max_price": 200}),
            FakeLLM.tool_call("get_product_details", {"product_id": "MN-HEA-0001"}, call_id="call-2"),
            FakeLLM.final("LISTO"),
            FakeLLM.final(final),
        ]
    )
    agent = ShoppingAgent(llm, registry, AgentConfig(), sleep=lambda _s: None)

    result = agent.run_turn(db, SESSION, "Quiero auriculares para llamadas de oficina, hasta USD 200")

    assert result.tools_used == ["search_products", "get_product_details"]
    assert result.recommended_product_ids == ["MN-HEA-0001"]
    assert result.fallback is False
    tool_messages = [m for m in llm.calls[1]["messages"] if m.role == "tool"]
    search_payload = json.loads(tool_messages[0].content)["result"]
    assert set(search_payload["products"][0]) <= SEARCH_MODEL_FIELDS  # contexto mínimo (D-22)
    assert "semantic" not in search_payload


@pytest.mark.parametrize(("sort", "ranking"), [("relevance", "target_price"), ("price_desc", "price_desc"), ("price_asc", "price_asc")])
def test_search_muestra_criterio_real_de_orden_al_modelo(db: Session, registry: ToolRegistry, sort: str, ranking: str) -> None:
    result = registry.execute("search_products", {"query": "headphones", "max_price": 200, "sort": sort}, _ctx(db))

    assert result.ok and result.data is not None
    payload = compact_tool_result(result.data, SEARCH_MODEL_FIELDS)
    assert payload["ranking"] == ranking
    assert all(product["current_price"] <= 200 for product in payload["products"])
