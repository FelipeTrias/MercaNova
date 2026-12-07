"""compare_products (Asistir): los datos salen de la base, nunca del modelo."""

import json

from sqlalchemy.orm import Session

from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolContext, ToolResult
from app.assistant.tools.catalog_tools import make_catalog_tools
from app.assistant.tools.compare_tools import TOOLS
from app.db.models import ProductSpec
from app.rag.ingest import ingest_catalog
from tests.catalog_data import seed_small_catalog
from tests.fakes import FakeLLM
from tests.rag_fakes import memory_index


def _ctx(db: Session, role: str = "customer") -> ToolContext:
    return ToolContext(db=db, session_id="sess-compare", run_id="run-test", role=role)


def _seed(db: Session) -> None:
    seed_small_catalog(db)
    db.add_all(
        [
            ProductSpec(product_id="MN-HEA-0001", attribute_group="Audio", attribute_name="Driver", value_text=None, value_number=40, unit="mm"),
            ProductSpec(product_id="MN-HEA-0002", attribute_group="Audio", attribute_name="Driver", value_text=None, value_number=50, unit="mm"),
            ProductSpec(product_id="MN-HEA-0001", attribute_group="Battery", attribute_name="Battery life", value_text="30 h", value_number=None, unit=None),
        ]
    )
    db.commit()


def test_compara_con_precio_stock_y_specs_de_la_base(db_session: Session) -> None:
    _seed(db_session)

    result = build_registry(TOOLS).execute("compare_products", {"product_ids": ["MN-HEA-0001", "MN-HEA-0002"]}, _ctx(db_session))

    assert result.ok, result.error
    first, second = result.data["products"]
    assert (first["product_id"], first["price"]) == ("MN-HEA-0001", "US$ 150,00")
    assert second["price"] == "US$ 90,00"
    assert first["features"] == [{"attribute": "Driver", "value": "40 mm"}]  # "Battery life" solo lo tiene uno
    assert second["features"] == [{"attribute": "Driver", "value": "50 mm"}]


def test_un_solo_producto_valido_es_error_como_tool_result(db_session: Session) -> None:
    _seed(db_session)

    result = build_registry(TOOLS).execute("compare_products", {"product_ids": ["MN-HEA-0001", "MN-XXX-9999"]}, _ctx(db_session))

    assert not result.ok
    assert "al menos 2 productos" in (result.error or "")


def test_argumentos_invalidos_vuelven_como_error(db_session: Session) -> None:
    _seed(db_session)
    registry = build_registry(TOOLS)

    assert not registry.execute("compare_products", {"product_ids": ["MN-HEA-0001"]}, _ctx(db_session)).ok
    assert not registry.execute("compare_products", {"product_ids": ["hola", "chau"]}, _ctx(db_session)).ok


def test_rol_sin_permiso_es_rechazado(db_session: Session) -> None:
    _seed(db_session)

    result = build_registry(TOOLS).execute("compare_products", {"product_ids": ["MN-HEA-0001", "MN-HEA-0002"]}, _ctx(db_session, role="guest"))

    assert not result.ok


def _agent_with(db: Session, llm: FakeLLM) -> ShoppingAgent:
    index = memory_index()
    ingest_catalog(db, index)
    registry = build_registry([*make_catalog_tools(lambda: index), *TOOLS])
    return ShoppingAgent(llm, registry, AgentConfig(), sleep=lambda _s: None)


def _recommend_two(message: str = "Los dos más baratos son los Budget Headphones y los Blaster Gaming Headphones.") -> str:
    return json.dumps({"intent": "recommend", "message": message, "recommended_product_ids": ["MN-HEA-0003", "MN-HEA-0002"]}, ensure_ascii=False)


# Bug de las evals (guard-compare-specs): qwen busca bien los productos pero responde "recommend" sin llamar a
# compare_products. Si el usuario pidió comparar, el loop completa la comparación con los datos de la base (D-31).
def test_si_pidio_comparar_y_el_modelo_solo_recomendo_el_loop_compara(db_session: Session) -> None:
    _seed(db_session)
    llm = FakeLLM([FakeLLM.tool_call("search_products", {"query": "headphones", "sort": "price_asc"}), FakeLLM.final("LISTO"), FakeLLM.final(_recommend_two())])

    result = _agent_with(db_session, llm).run_turn(db_session, "sess-compare", "Compará los dos auriculares más baratos")

    assert result.intent == "compare"
    assert result.compare_product_ids == ["MN-HEA-0003", "MN-HEA-0002"]
    assert result.tools_used == ["search_products", "compare_products"]
    assert result.llm_calls == 3  # sin llamadas extra al modelo
    assert result.fallback is False


def test_sin_pedido_de_comparar_la_recomendacion_queda_igual(db_session: Session) -> None:
    _seed(db_session)
    llm = FakeLLM([FakeLLM.tool_call("search_products", {"query": "headphones", "sort": "price_asc"}), FakeLLM.final("LISTO"), FakeLLM.final(_recommend_two())])

    result = _agent_with(db_session, llm).run_turn(db_session, "sess-compare", "Mostrame los auriculares más baratos")

    assert result.intent == "recommend"
    assert result.compare_product_ids == []
    assert "compare_products" not in result.tools_used


def test_con_un_solo_producto_no_hay_comparacion(db_session: Session) -> None:
    _seed(db_session)
    final = json.dumps({"intent": "recommend", "message": "Te recomiendo los Budget Headphones.", "recommended_product_ids": ["MN-HEA-0003"]}, ensure_ascii=False)
    llm = FakeLLM([FakeLLM.tool_call("search_products", {"query": "headphones", "sort": "price_asc"}), FakeLLM.final("LISTO"), FakeLLM.final(final)])

    result = _agent_with(db_session, llm).run_turn(db_session, "sess-compare", "Compará auriculares baratos")

    assert result.intent == "recommend"
    assert "compare_products" not in result.tools_used


def test_si_compare_products_falla_queda_la_recomendacion(db_session: Session) -> None:
    _seed(db_session)
    llm = FakeLLM([FakeLLM.tool_call("search_products", {"query": "headphones", "sort": "price_asc"}), FakeLLM.final("LISTO"), FakeLLM.final(_recommend_two())])
    agent = _agent_with(db_session, llm)
    real_execute = agent.registry.execute

    def failing_compare(name, arguments, ctx):  # type: ignore[no-untyped-def]
        if name == "compare_products":
            return ToolResult(tool_name=name, ok=False, data=None, error="No se pudo comparar.", error_code="DOMAIN_ERROR", duration_ms=1.0)
        return real_execute(name, arguments, ctx)

    agent.registry.execute = failing_compare  # type: ignore[method-assign]

    result = agent.run_turn(db_session, "sess-compare", "Compará los dos auriculares más baratos")

    assert result.intent == "recommend"
    assert result.compare_product_ids == []
    assert result.fallback is False


def test_get_related_products_quedo_fuera_del_alcance() -> None:
    names = {schema["function"]["name"] for schema in build_registry().schemas_for("customer")}
    assert "compare_products" in names
    assert "get_related_products" not in names
