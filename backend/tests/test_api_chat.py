"""Endpoints del chat (Asistir, PR D) con FakeLLM y las tools reales sobre el catálogo chico."""

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.chat import get_agent
from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.factual_queries import requested_price_ceiling
from app.assistant.llm_client import LLMError, LLMResponse
from app.assistant.tools import build_registry
from app.db.models import Category, Product, ProductSpec
from app.services import chat_history, search
from app.services.comparison import build_comparison, format_price
from tests.catalog_data import seed_small_catalog
from tests.factories import make_brand, make_product, make_warehouse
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


@pytest.mark.parametrize("value", ["Yes", "No", None])
def test_chat_responde_multipoint_del_producto_pedido(chat_client: Any, db_session: Session, value: str | None) -> None:
    product = make_product(db_session, "MN-HDP-0015", name="Nimbus Quiet 453")
    if value is not None:
        db_session.add(ProductSpec(product_id=product.product_id, attribute_group="Connectivity", attribute_name="Multipoint", value_text=value))
    db_session.commit()
    client, llm = chat_client([
        _detail("MN-HEA-0001"),
        FakeLLM.final(_reply(intent="recommend", message="Te recomiendo los Calm Office Headphones.", recommended_product_ids=["MN-HEA-0001"])),
    ])

    body = client.post("/api/chat", json={"session_id": SESSION, "message": "Los Nimbus Quiet 453 tienen conectividad multipoint?"}).json()

    assert not body["fallback"] and not body["needs_clarification"]
    assert body["recommended_product_ids"] == [] and llm.calls == []
    assert product.name in body["message"]
    expected = {"Yes": "tiene conectividad multipoint", "No": "no tiene conectividad multipoint", None: "no especifica"}
    assert expected[value] in body["message"]


def test_chat_responde_cancelacion_activa_desde_la_ficha(chat_client: Any, db_session: Session) -> None:
    product = make_product(db_session, "MN-HDP-0015", name="Nimbus Quiet 453")
    db_session.add(ProductSpec(product_id=product.product_id, attribute_group="Audio", attribute_name="Active Noise Cancellation", value_text="No"))
    db_session.commit()
    client, llm = chat_client([])

    body = client.post("/api/chat", json={"session_id": SESSION, "message": "¿El Nimbus Quiet 453 tiene ANC?"}).json()

    assert "Nimbus Quiet 453 no tiene cancelación activa de ruido" in body["message"]
    assert not body["fallback"] and llm.calls == []


@pytest.mark.parametrize(
    ("stock", "pickup_enabled", "expected"),
    [(4, True, "4 unidades disponibles para retiro"), (0, True, "No hay unidades disponibles"), (4, False, "no tiene retiro habilitado")],
)
def test_chat_retiro_usa_el_producto_del_turno_anterior(
    chat_client: Any, db_session: Session, stock: int, pickup_enabled: bool, expected: str,
) -> None:
    warehouse = make_warehouse(db_session, "WH-MAL-001", pickup_enabled=pickup_enabled)
    warehouse.name, warehouse.city, warehouse.department = "MercaNova Maldonado", "Maldonado", "Maldonado"
    product = make_product(db_session, "MN-HDP-0015", name="Nimbus Quiet 453", stock={warehouse.warehouse_id: stock, "WH-OTRO": 42})
    product.not_recommended_for = "air travel"
    db_session.commit()
    client, llm = chat_client([])
    client.post("/api/chat", json={"session_id": SESSION, "message": "me recomendas el nimbus quiet 453 para usar en el avion?"})

    for _ in range(2):
        body = client.post("/api/chat", json={"session_id": SESSION, "message": "y puedo retirarlos en maldonado??"}).json()
        assert not body["fallback"] and not body["needs_clarification"] and not body["cart_updated"]
        assert expected in body["message"] and warehouse.name in body["message"]
        assert "42" not in body["message"]
    assert llm.calls == []


def test_chat_pide_el_producto_si_el_retiro_es_ambiguo(chat_client: Any, db_session: Session) -> None:
    warehouse = make_warehouse(db_session, "WH-MAL-001")
    warehouse.name, warehouse.city, warehouse.department = "MercaNova Maldonado", "Maldonado", "Maldonado"
    db_session.commit()
    client, llm = chat_client([
        _detail("MN-HEA-0001"),
        _detail("MN-HEA-0002"),
        FakeLLM.final(_reply(intent="recommend", message="Estas son dos opciones.", recommended_product_ids=["MN-HEA-0001", "MN-HEA-0002"])),
    ])
    client.post("/api/chat", json={"session_id": SESSION, "message": "Busco alternativas a los Calm Office Headphones."})
    model_calls = len(llm.calls)

    body = client.post("/api/chat", json={"session_id": SESSION, "message": "y puedo retirarlos en maldonado??"}).json()

    assert body["needs_clarification"] and not body["cart_updated"]
    assert "qué producto" in body["clarification_question"].lower()
    assert len(llm.calls) == model_calls


@pytest.mark.parametrize(("limit", "expected"), [(150, ["MN-HDP-0030"]), (100, [])])
def test_chat_recomienda_para_avion_solo_si_la_ficha_lo_respalda(
    chat_client: Any, db_session: Session, monkeypatch: pytest.MonkeyPatch, limit: int, expected: list[str],
) -> None:
    for product_id, price, use, warning, stock in [
        ("MN-HDP-0030", 124.38, "music; travel", None, 2),
        ("MN-HDP-0031", 74.45, "music; travel", "air travel", 2),
        ("MN-HDP-0032", 85, "commuting", None, 2),
        ("MN-HDP-0033", 150, "travel", None, 2),
        ("MN-HDP-0034", 80, "travel", None, 0),
    ]:
        product = make_product(db_session, product_id, name=product_id, price=price, stock={"WH-1": stock})
        product.recommended_for, product.not_recommended_for = use, warning
    db_session.commit()
    monkeypatch.setattr(search, "_semantic_order", lambda *_args: (None, False))
    client, llm = chat_client([])

    response = client.post("/api/chat", json={
        "session_id": SESSION, "message": f"Que auriculares por menos de {limit} dolares me recomiendas para el avion",
    })

    assert response.status_code == 200 and llm.calls == []
    assert response.json()["recommended_product_ids"] == expected
    if not expected:
        assert "No encontré" in response.json()["message"]


def test_chat_lista_retiros_por_marca_entre_las_opciones_mostradas(chat_client: Any, db_session: Session) -> None:
    vector = make_brand(db_session, "BR-VEC", "Vector")
    for warehouse_id, name, enabled in [
        ("WH-CAN-001", "MercaNova Canelones", True),
        ("WH-MAL-001", "MercaNova Maldonado", True),
        ("WH-COL-001", "MercaNova Colonia", True),
        ("WH-OTRO", "Depósito sin retiro", False),
    ]:
        make_warehouse(db_session, warehouse_id, pickup_enabled=enabled).name = name
    product = make_product(db_session, "MN-HDP-0004", name="Vector Air 690", brand_id=vector.brand_id, stock={
        "WH-CAN-001": 2, "WH-MAL-001": 5, "WH-COL-001": 0, "WH-OTRO": 8,
    })
    make_product(db_session, "MN-HDP-0005", name="Vector Air 560", brand_id=vector.brand_id)
    db_session.commit()
    client, llm = chat_client([
        _detail(product.product_id), _detail("MN-HEA-0002"),
        FakeLLM.final(_reply(intent="recommend", message="Estas son dos opciones.", recommended_product_ids=[product.product_id, "MN-HEA-0002"])),
    ])
    client.post("/api/chat", json={"session_id": SESSION, "message": "Busco auriculares."})
    calls = len(llm.calls)

    result = client.post("/api/chat", json={"session_id": SESSION, "message": "y los vector donde los puedo retirar"}).json()

    assert not result["fallback"] and not result["cart_updated"] and len(llm.calls) == calls
    assert "Vector Air 690" in result["message"] and result["recommended_product_ids"] == []
    assert "MercaNova Canelones (2)" in result["message"] and "MercaNova Maldonado (5)" in result["message"]
    assert "Colonia" not in result["message"] and "Depósito sin retiro" not in result["message"]


@pytest.mark.parametrize("question", [
    "y no hay ninguno un poco mas caro pero que no supere los 200 usd? alrededor de los 150",
    "alrededor de los 150",
])
def test_chat_refina_presupuesto_de_musica_con_una_busqueda_nueva(chat_client: Any, db_session: Session, question: str) -> None:
    for key, price, use, stock in [
        ("0101", 29.18, "music", 3), ("0102", 71.31, "music", 3), ("0103", 151, "music", 3),
        ("0104", 149, "music", 3), ("0105", 154, "music", 3), ("0106", 150, "calls", 3),
        ("0107", 150, "music", 0), ("0108", 201, "music", 3),
    ]:
        product_id = f"MN-HDP-{key}"
        product = make_product(db_session, product_id, name=product_id, price=price, stock={"WH-1": stock})
        product.recommended_for = use
    db_session.commit()
    chat_history.save_user_message(db_session, SESSION, "necesito unos auriculares por menos de 200 usd para escuchar musica")
    chat_history.save_assistant_message(db_session, SESSION, "Estas son dos opciones.", "run_previous", {
        "recommended_product_ids": ["MN-HDP-0101", "MN-HDP-0102"],
    })
    client, llm = chat_client([])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": question})

    assert response.status_code == 200 and llm.calls == []
    body = response.json()
    assert body["recommended_product_ids"] == ["MN-HDP-0104", "MN-HDP-0103", "MN-HDP-0105"]
    assert body["comparison"] is None and not body["fallback"]


@pytest.mark.parametrize(("limit", "expected"), [
    ("menos de", ["MN-HDP-0203", "MN-HDP-0207", "MN-HDP-0202"]),
    ("hasta", ["MN-HDP-0204", "MN-HDP-0203", "MN-HDP-0207"]),
])
def test_chat_prioriza_auriculares_para_musica_cerca_del_tope(
    chat_client: Any, db_session: Session, limit: str, expected: list[str],
) -> None:
    for key, price, use in [
        ("0201", 30, "music"), ("0202", 190, "music"), ("0203", 199.99, "music"),
        ("0204", 200, "music"), ("0205", 199.98, "video calls"), ("0206", 200.01, "music"), ("0207", 195, "music"),
    ]:
        product_id = f"MN-HDP-{key}"
        product = make_product(db_session, product_id, name=product_id, price=price)
        product.recommended_for = use
    db_session.commit()
    client, llm = chat_client([])

    response = client.post("/api/chat", json={
        "session_id": SESSION, "message": f"necesito unos auriculares {limit} 200 usd para escuchar musica",
    })

    assert response.status_code == 200 and llm.calls == []
    assert response.json()["recommended_product_ids"] == expected


@pytest.mark.parametrize("category", [None, {"description": "Networking Cables"}, "Networking Cables"])
def test_chat_recibe_resultado_vacio_para_cable_inexistente(chat_client: Any, category: str | dict[str, str] | None) -> None:
    client, llm = chat_client([
        FakeLLM.tool_call("search_products", {"query": "ethernet cable", "category": category, "max_price": 200}),
        FakeLLM.final(_reply(message="No encontré un cable Ethernet con esos filtros. ¿Querías otro artículo o puedo ayudarte con otra búsqueda?")),
    ])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": "Busco un cable ethernet por menos de 200 usd."})

    assert response.status_code == 200 and response.json()["recommended_product_ids"] == []
    result = json.loads(next(message.content for message in llm.calls[1]["messages"] if message.role == "tool"))["result"]
    assert result["products"] == [] and "otra búsqueda" in result["message"]


def test_mouse_zurdo_solo_recomienda_forma_ambidiestra(chat_client: Any, db_session: Session) -> None:
    db_session.add(Category(subcategory_id="SC-MSE-1", category_id="CAT-MSE", category_name="Mice", subcategory_name="General", department="Computing", sort_order=1))
    for product_id, shape in [("MN-MSE-0004", "Vertical Ergonomic"), ("MN-MSE-0005", "Ambidextrous")]:
        product = make_product(db_session, product_id, name=product_id, category="Mice", price=110)
        db_session.add(ProductSpec(product_id=product.product_id, attribute_group="Design", attribute_name="Shape", value_text=shape))
    db_session.commit()
    client, _ = chat_client([
        FakeLLM.tool_call("search_products", {"query": "mouse for office", "max_price": 120}),
        FakeLLM.final(_reply(intent="recommend", message="Los dos son para zurdos.", recommended_product_ids=["MN-MSE-0004", "MN-MSE-0005"])),
    ])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": "Necesito un mouse para la oficina, soy zurdo y no quiero gastar mas de 120 usd"})

    assert response.status_code == 200
    assert response.json()["recommended_product_ids"] == ["MN-MSE-0005"]
    assert "ambidiestra" in response.json()["message"]
    follow_up = client.post("/api/chat", json={"session_id": SESSION, "message": "no hay mouse para zurdos?"})
    assert follow_up.json()["recommended_product_ids"] == ["MN-MSE-0005"]


@pytest.mark.parametrize("proposes_search", [True, False])
def test_chat_cambia_de_monitor_a_mouse_y_luego_a_computadora(
    chat_client: Any, db_session: Session, proposes_search: bool,
) -> None:
    for order, (prefix, category) in enumerate([("MSE", "Mice"), ("LAP", "Laptops")], start=4):
        db_session.add(Category(subcategory_id=f"SC-{prefix}-1", category_id=f"CAT-{prefix}", category_name=category, subcategory_name="General", department="Computing", sort_order=order))
    monitor = db_session.get(Product, "MN-MON-0001")
    assert monitor is not None and monitor.price is not None
    monitor.price.current_price_cents = monitor.price.list_price_cents = 35_000
    mouse = make_product(db_session, "MN-MSE-0001", name="Mouse Arc", category="Mice", price=350)
    laptop = make_product(db_session, "MN-LAP-0001", name="Laptop Air", category="Laptops", price=900)
    db_session.commit()
    computer_turn = [
        FakeLLM.tool_call("search_products", {"query": "mouse for office", "category": "Mice", "left_handed": True, "max_price": 300, "recommended_use": "office work"}),
        FakeLLM.final(_reply(intent="recommend", message="Encontré la Laptop Air en el catálogo.", recommended_product_ids=[laptop.product_id])),
    ] if proposes_search else [FakeLLM.final("LISTO")]
    client, llm = chat_client([
        FakeLLM.tool_call("search_products", {"query": "monitor for work"}),
        FakeLLM.final("LISTO"),
        FakeLLM.tool_call("search_products", {"query": "monitor for work", "category": "Monitors", "max_price": 300}),
        FakeLLM.final(_reply(intent="recommend", message="Encontré el Mouse Arc en el catálogo.", recommended_product_ids=[mouse.product_id])),
        *computer_turn,
    ])

    results = [client.post("/api/chat", json={"session_id": SESSION, "message": message}).json() for message in (
        "Un monitor para trabajar, hasta 300 dólares", "necesito un mouse", "soy zurdo preciso una computadora",
    )]

    assert results[0]["needs_clarification"] and results[0]["recommended_product_ids"] == []
    assert results[1]["recommended_product_ids"] == [mouse.product_id]
    assert results[2]["recommended_product_ids"] == [laptop.product_id]
    assert "ambidiestra" not in results[2]["message"]
    assert [message.role for message in llm.calls[2]["messages"]] == ["system", "user"]
    assert [message.role for message in llm.calls[4]["messages"]] == ["system", "user"]


def test_mouse_zurdo_gamer_retoma_el_uso_y_tope_en_una_repregunta(chat_client: Any, db_session: Session) -> None:
    db_session.add(Category(subcategory_id="SC-MSE-1", category_id="CAT-MSE", category_name="Mice", subcategory_name="General", department="Computing", sort_order=4))
    for number, use, price in [(1, "office work", 40), (2, "gaming", 45), (3, "gaming", 70)]:
        product = make_product(db_session, f"MN-MSE-{number:04d}", category="Mice", price=price)
        product.recommended_for = use
        db_session.add(ProductSpec(product_id=product.product_id, attribute_group="Design", attribute_name="Shape", value_text="Ambidextrous"))
    db_session.commit()
    chat_history.save_user_message(db_session, SESSION, "Busco un ratón gamer hasta 50")
    chat_history.save_assistant_message(db_session, SESSION, "Encontré opciones.", "run_previous", {})
    client, llm = chat_client([])

    result = client.post("/api/chat", json={"session_id": SESSION, "message": "¿Y para zurdos?"}).json()

    assert result["recommended_product_ids"] == ["MN-MSE-0002"]
    assert "jugar" in result["message"] and llm.calls == []


@pytest.mark.parametrize(("phrase", "price"), [
    ("Una laptop hasta 500", 500.0),
    ("Busco una laptop por debajo de 500 USD", 499.99),
    ("Un mouse de menos de U$S 50", 49.99),
    ("Una laptop con hasta 16 GB de RAM y un tope de $ 1.200", 1200.0),
    ("Quiero un monitor con menos de 30 pulgadas", None),
])
def test_chat_reconoce_topes_y_distingue_medidas(phrase: str, price: float | None) -> None:
    assert requested_price_ceiling(phrase) == price


def test_laptop_gamer_mas_barata_respeta_el_tope_explicito(chat_client: Any, db_session: Session) -> None:
    db_session.add(Category(subcategory_id="SC-LAP-1", category_id="CAT-LAP", category_name="Laptops", subcategory_name="Gaming", department="Computing", sort_order=4))
    product = make_product(db_session, "MN-LAP-0001", name="Laptop Gamer", category="Laptops", price=900)
    product.recommended_for = "gaming"
    db_session.commit()
    client, llm = chat_client([])

    limited = client.post("/api/chat", json={"session_id": SESSION, "message": "¿Cuál es la laptop gamer más barata por debajo de 900 USD?"}).json()
    included = client.post("/api/chat", json={"session_id": SESSION, "message": "¿Cuál es la laptop gamer más barata hasta 900?"}).json()

    assert "No encontré" in limited["message"] and "Laptop Gamer" not in limited["message"]
    assert "Laptop Gamer" in included["message"] and "900,00" in included["message"] and llm.calls == []


def test_laptop_gamer_revalida_categoria_y_uso_despues_de_reparar(chat_client: Any, db_session: Session) -> None:
    db_session.add(Category(subcategory_id="SC-LAP-1", category_id="CAT-LAP", category_name="Laptops", subcategory_name="General", department="Computing", sort_order=4))
    gamer = make_product(db_session, "MN-LAP-0001", name="Laptop Gamer", category="Laptops")
    gamer.recommended_for = "gaming"
    office = make_product(db_session, "MN-LAP-0002", name="Laptop Office", category="Laptops")
    db_session.commit()
    client, _ = chat_client([
        FakeLLM.tool_call("search_products", {"query": "laptop"}),
        _detail("MN-HEA-0001"),
        _detail(office.product_id),
        FakeLLM.final(_reply(intent="recommend", message="Te recomiendo estos auriculares.", recommended_product_ids=["MN-HEA-0001"])),
        FakeLLM.final(_reply(intent="recommend", message="Esta laptop sirve para gaming.", recommended_product_ids=[office.product_id])),
    ])

    result = client.post("/api/chat", json={"session_id": SESSION, "message": "Necesito una laptop gamer"}).json()

    assert result["fallback"] and result["recommended_product_ids"] == []


@pytest.mark.parametrize("message", [
    "¿Hay stock del MN-HEA-0001 en Atlantis?", "¿El MN-HEA-0001 tiene stock en Atlantis?",
])
def test_stock_en_ubicacion_desconocida_pide_el_deposito(chat_client: Any, message: str) -> None:
    client, llm = chat_client([])

    result = client.post("/api/chat", json={"session_id": SESSION, "message": message}).json()

    assert result["needs_clarification"] and "depósito" in result["message"] and llm.calls == []


def test_laptop_gamer_sin_presupuesto_no_inventa_tope_y_repregunta_busca(chat_client: Any, db_session: Session) -> None:
    db_session.add(Category(subcategory_id="SC-LAP-1", category_id="CAT-LAP", category_name="Laptops", subcategory_name="Gaming", department="Computing", sort_order=1))
    gamer = make_product(db_session, "MN-LAP-0001", name="Laptop Gamer", category="Laptops", price=1500)
    gamer.recommended_for = "gaming"
    general = make_product(db_session, "MN-LAP-0002", name="Laptop Office", category="Laptops", price=900)
    general.recommended_for = "office work"
    db_session.commit()
    client, _ = chat_client([
        FakeLLM.tool_call("search_products", {"query": "gamer laptop", "max_price": 500}),
        FakeLLM.final(_reply(intent="recommend", message="Tiene más RAM y es más potente.", recommended_product_ids=[gamer.product_id])),
        FakeLLM.final("LISTO"),
    ])

    first = client.post("/api/chat", json={"session_id": SESSION, "message": "necesito una laptop gamer"}).json()
    second = client.post("/api/chat", json={"session_id": SESSION, "message": "necesito una laptop"}).json()

    assert first["recommended_product_ids"] == [gamer.product_id]
    assert "más RAM" not in first["message"] and "gaming" in first["message"]
    assert second["recommended_product_ids"]
    assert not first["fallback"] and not second["fallback"]


@pytest.mark.parametrize("proposes_search", [True, False])
def test_laptop_conserva_tope_del_turno_anterior_hasta_una_nueva_busqueda(
    chat_client: Any, db_session: Session, proposes_search: bool,
) -> None:
    db_session.add(Category(subcategory_id="SC-LAP-1", category_id="CAT-LAP", category_name="Laptops", subcategory_name="Gaming", department="Computing", sort_order=1))
    product = make_product(db_session, "MN-LAP-0001", name="Laptop Gamer", category="Laptops", price=900)
    product.recommended_for = "gaming"
    db_session.commit()
    chat_history.save_user_message(db_session, SESSION, "necesito una laptop para jugar juegos y tengo 400 usd")
    chat_history.save_assistant_message(db_session, SESSION, "No encontré una opción.", "run_previous", {})
    script = [
        FakeLLM.tool_call("search_products", {"query": "gaming laptop", "max_price": 500}),
        FakeLLM.final("LISTO"),
    ] if proposes_search else [FakeLLM.final("LISTO")]
    client, _ = chat_client([*script, FakeLLM.final("LISTO")])

    follow_up = client.post("/api/chat", json={"session_id": SESSION, "message": "necesito una laptop gamer"}).json()
    minimum = client.post("/api/chat", json={"session_id": SESSION, "message": "cuanto es el minimo que tengo que gastar para comprar una laptop gamer"}).json()
    new_search = client.post("/api/chat", json={"session_id": SESSION, "message": "necesito una laptop gamer"}).json()

    assert follow_up["recommended_product_ids"] == [] and follow_up["needs_clarification"]
    assert "US$ 400,00" in follow_up["message"] and "Seguís con ese presupuesto" in follow_up["clarification_question"]
    assert "900,00" in minimum["message"] and "Laptop Gamer" in minimum["message"] and not minimum["fallback"]
    assert new_search["recommended_product_ids"] == [product.product_id] and not new_search["fallback"]


@pytest.mark.parametrize(("phrase", "first_id"), [
    ("de menos de USD 200", "MN-HDP-0212"),
    ("más baratos de menos de 200 usd", "MN-HDP-0211"),
    ("de menos de 200 usd, alrededor de 30 usd", "MN-HDP-0211"),
])
def test_chat_aplica_tope_y_preferencia_a_la_busqueda_del_modelo(
    chat_client: Any, db_session: Session, phrase: str, first_id: str,
) -> None:
    for key, price in [("0211", 30), ("0212", 199.99), ("0213", 200)]:
        make_product(db_session, f"MN-HDP-{key}", name=f"Headphone {key}", price=price)
    db_session.commit()
    client, llm = chat_client([
        FakeLLM.tool_call("search_products", {"query": "headphones", "max_price": 230, "target_price": 100}),
        FakeLLM.final(_reply(message="Encontré opciones.")),
    ])

    response = client.post("/api/chat", json={"session_id": SESSION, "message": f"Busco auriculares {phrase} para llamadas."})

    assert response.status_code == 200
    payload = next(message.content for message in llm.calls[1]["messages"] if message.role == "tool")
    result = json.loads(payload)["result"]
    assert result["products"][0]["product_id"] == first_id
    assert all(product["current_price"] < 200 for product in result["products"])
