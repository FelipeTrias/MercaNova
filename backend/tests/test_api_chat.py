"""Endpoints del chat (Asistir, PR D) con FakeLLM y las tools reales sobre el catálogo chico."""

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.chat import get_agent
from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.llm_client import LLMError, LLMResponse
from app.assistant.tools import build_registry
from app.services.comparison import build_comparison, format_price
from tests.catalog_data import seed_small_catalog
from tests.factories import make_product, make_warehouse
from tests.fakes import FakeLLM

SESSION = "sess-chat-0001"


def _reply(**fields: Any) -> str:
    return json.dumps({"intent": "inform", "message": "Listo.", **fields}, ensure_ascii=False)


def _detail(product_id: str, call_id: str = "call-1") -> LLMResponse:
    return FakeLLM.tool_call("get_product_details", {"product_id": product_id}, call_id=call_id)


@pytest.fixture
def chat_client(app: FastAPI, db_session: Session) -> Any:
    """Devuelve una función que arma el cliente con el guion del LLM."""
    seed_small_catalog(db_session)

    def make(script: list[LLMResponse | LLMError]) -> tuple[TestClient, FakeLLM]:
        llm = FakeLLM(script)
        agent = ShoppingAgent(llm, build_registry(), AgentConfig(), sleep=lambda _s: None)
        app.dependency_overrides[get_agent] = lambda: agent
        return TestClient(app, raise_server_exceptions=False), llm

    return make


def _events(text: str) -> list[tuple[str, dict[str, Any]]]:
    parsed = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        parsed.append((lines["event"], json.loads(lines["data"])))
    return parsed


def test_chat_devuelve_la_respuesta_con_ids_recomendados(chat_client: Any) -> None:
    client, llm = chat_client([
        _detail("MN-HEA-0001"),
        FakeLLM.final(_reply(intent="recommend", message="Te recomiendo los Calm Office Headphones para llamadas.", recommended_product_ids=["MN-HEA-0001"])),
    ])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": "Quiero auriculares para la oficina"})

    assert response.status_code == 200
    body = response.json()
    assert body["recommended_product_ids"] == ["MN-HEA-0001"]
    assert body["fallback"] is False and body["comparison"] is None
    assert body["run_id"]
    assert llm.remaining == 0


def test_chat_arma_la_comparacion_con_datos_de_la_base(chat_client: Any) -> None:
    client, _ = chat_client([
        _detail("MN-HEA-0001"),
        _detail("MN-HEA-0002", call_id="call-2"),
        FakeLLM.final(_reply(intent="compare", message="Acá tenés la comparación.", compare_product_ids=["MN-HEA-0001", "MN-HEA-0002"])),
    ])

    body = client.post("/api/chat", json={"session_id": SESSION, "message": "Compará esos dos auriculares"}).json()

    comparison = body["comparison"]
    assert comparison["product_ids"] == ["MN-HEA-0001", "MN-HEA-0002"]
    price = next(row for row in comparison["rows"] if row["attribute"] == "Precio")
    assert price["values"] == {"MN-HEA-0001": "US$ 150,00", "MN-HEA-0002": "US$ 90,00"}


def test_falla_del_llm_devuelve_fallback_y_no_un_error(chat_client: Any) -> None:
    client, _ = chat_client([LLMError("Ollama no responde", retryable=False)])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": "Hola"})

    assert response.status_code == 200
    assert response.json()["fallback"] is True


@pytest.mark.parametrize("message", ["", "   ", "x" * 1001])
def test_mensaje_invalido_es_422(chat_client: Any, message: str) -> None:
    client, llm = chat_client([])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": message})

    assert response.status_code == 422
    assert llm.calls == []


def test_historial_devuelve_los_mensajes_en_orden(chat_client: Any) -> None:
    client, _ = chat_client([
        _detail("MN-HEA-0001"),
        FakeLLM.final(_reply(intent="recommend", message="Te recomiendo los Calm Office Headphones.", recommended_product_ids=["MN-HEA-0001"])),
    ])
    client.post("/api/chat", json={"session_id": SESSION, "message": "Auriculares para la oficina"})

    history = client.get("/api/chat/history", params={"session_id": SESSION}).json()

    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "Auriculares para la oficina"
    assert history[1]["recommended_product_ids"] == ["MN-HEA-0001"]
    assert client.get("/api/chat/history", params={"session_id": "otra-sesion"}).json() == []


def test_stream_emite_pasos_y_la_respuesta_final(chat_client: Any) -> None:
    client, _ = chat_client([
        _detail("MN-HEA-0001"),
        FakeLLM.final(_reply(intent="recommend", message="Te recomiendo los Calm Office Headphones.", recommended_product_ids=["MN-HEA-0001"])),
    ])

    response = client.post("/api/chat/stream", json={"session_id": SESSION, "message": "Auriculares para la oficina"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert events[-1][0] == "final"
    assert events[-1][1]["recommended_product_ids"] == ["MN-HEA-0001"]
    labels = [data["label"] for name, data in events if name == "step"]
    assert "Mirando la ficha del producto…" in labels
    assert "Listo" not in labels


def test_stream_valida_el_mensaje_antes_de_empezar(chat_client: Any) -> None:
    client, _ = chat_client([])

    assert client.post("/api/chat/stream", json={"session_id": SESSION, "message": "  "}).status_code == 422


def test_status_informa_el_modelo_aunque_ollama_no_responda(client: TestClient) -> None:
    body = client.get("/api/chat/status").json()

    assert body["provider"] in {"ollama", "openai"}
    assert body["model"]
    assert body["accelerated"] in {True, False, None}


def test_comparacion_ignora_ids_inexistentes_y_necesita_dos(db_session: Session) -> None:
    seed_small_catalog(db_session)

    assert build_comparison(db_session, ["MN-HEA-0001", "MN-XXX-9999"]) is None
    table = build_comparison(db_session, ["MN-HEA-0001", "MN-HEA-0001", "MN-HEA-0009"])
    assert table is not None and table.product_ids == ["MN-HEA-0001", "MN-HEA-0009"]
    availability = next(row for row in table.rows if row.attribute == "Disponibilidad")
    assert availability.values["MN-HEA-0009"] == "No disponible"


def test_formato_de_precio() -> None:
    assert format_price(1299.9) == "US$ 1.299,90"
    assert format_price(30) == "US$ 30,00"


@pytest.mark.parametrize(
    "claim",
    [
        "Hay stock de Vector Air 560 en Maldonado.",
        "Vector Air 560: 54 unidades disponibles en Maldonado.",
        "Podés retirar el Vector Air 560 en MercaNova Maldonado.",
        "Sí, hay 54 unidades disponibles.",
        "Sí, hay.",
        "En Maldonado lo tenemos.",
    ],
)
def test_chat_no_confunde_stock_total_con_stock_en_maldonado(chat_client: Any, db_session: Session, claim: str) -> None:
    product_id = "MN-HDP-0005"
    warehouse = make_warehouse(db_session, "WH-MAL-001")
    warehouse.name, warehouse.city, warehouse.department = "MercaNova Maldonado", "Maldonado", "Maldonado"
    make_product(db_session, product_id, name="Vector Air 560", stock={warehouse.warehouse_id: 0, "WH-TEST-CEN": 54})
    db_session.commit()
    client, _ = chat_client([
        FakeLLM.tool_call("get_price_and_stock", {"product_id": product_id}),
        FakeLLM.final(_reply(message=claim)),
        FakeLLM.final(_reply(message=claim)),
    ])

    detail = client.get(f"/api/products/{product_id}").json()
    assert detail["available"] == 54
    assert next(w for w in detail["stock_by_warehouse"] if w["warehouse_id"] == warehouse.warehouse_id)["available"] == 0
    response = client.post("/api/chat/stream", json={"session_id": SESSION, "message": "Quiero consultar: ¿hay stock del Vector Air 560 en Maldonado?"})
    assert response.status_code == 200
    _, final = next(event for event in _events(response.text) if event[0] == "final")
    assert claim not in final["message"]
    assert "Disponibilidad por depósito" in final["message"]


def test_chat_respeta_la_ficha_si_consultan_nimbus_para_el_avion(chat_client: Any, db_session: Session) -> None:
    product = make_product(db_session, "MN-HDP-0015", name="Nimbus Quiet 453")
    product.recommended_for = "music; travel"
    product.not_recommended_for = "air travel"
    db_session.commit()
    client, _ = chat_client([
        _detail(product.product_id),
        FakeLLM.final(_reply(intent="recommend", message="El Nimbus Quiet 453 es ideal para viajar en avión.", recommended_product_ids=[product.product_id])),
    ])
    body = client.post("/api/chat", json={"session_id": SESSION, "message": "me recomendas el nimbus quiet 453 para usar en el avion?"}).json()
    assert body["fallback"] is False and body["recommended_product_ids"] == []
    assert "no lo recomienda para viajes en avión" in body["message"]


@pytest.mark.parametrize("local_stock", [0, 3])
def test_chat_resuelve_vector_560_y_lee_maldonado(chat_client: Any, db_session: Session, local_stock: int) -> None:
    warehouse = make_warehouse(db_session, "WH-MAL-001")
    warehouse.name = "MercaNova Maldonado"
    warehouse.city = warehouse.department = "Maldonado"
    make_product(db_session, "MN-HDP-0005", name="Vector Air 560", stock={warehouse.warehouse_id: local_stock, "WH-OTRO": 54})
    db_session.commit()
    client, _ = chat_client([FakeLLM.final(_reply(message="No encontramos el producto Vector 560."))])
    response = client.post("/api/chat/stream", json={"session_id": SESSION, "message": "hay stock en maldonado de los vector 560?"})
    assert response.status_code == 200
    _, final = next(event for event in _events(response.text) if event[0] == "final")
    assert "Vector Air 560" in final["message"] and "Maldonado" in final["message"]
    assert ("No hay unidades" if not local_stock else "3 unidades") in final["message"]
    assert final["recommended_product_ids"] == []
