"""Tests del loop del agente con FakeLLM y tools falsas (solo de test: las reales son de Descubrir y Comprar)."""

import json
import logging
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.assistant import prompts
from app.assistant.agent import TOOL_PHASE_MAX_OUTPUT_TOKENS, AgentConfig, AgentEvent, ShoppingAgent
from app.assistant.llm_client import LLMError, LLMResponse
from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolContext, ToolSpec
from app.assistant.tools.commerce_tools import AddToCartArgs
from app.errors import ConflictError
from app.services.chat_history import recent_messages
from tests.factories import make_product
from tests.fakes import FakeLLM

SESSION = "session-agent-01"
NEED = "Necesito auriculares cómodos para videollamadas, hasta USD 200. ¿Qué me recomendás?"


@pytest.fixture(autouse=True)
def _catalog(db_session: Session) -> None:
    """Los productos que devuelven las tools falsas existen en la base (el guardrail de salida lo verifica, PR C)."""
    make_product(db_session, "MN-HEA-0003", name="Aether Calm ANC", price=179.9)
    make_product(db_session, "MN-HEA-0011", name="NovaTech Voice Pro", price=129.5)


# ---------- Tools falsas ----------


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1)
    max_price: float | None = None


class IdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(pattern=r"^MN-[A-Z]{3}-\d{4}$")


PRODUCTS = [
    {"product_id": "MN-HEA-0003", "name": "Aether Calm ANC", "brand": "Aether", "current_price": 179.9, "description": "larga " * 50, "internal_score": 9},
    {"product_id": "MN-HEA-0011", "name": "NovaTech Voice Pro", "brand": "NovaTech", "current_price": 129.5, "description": "larga " * 50, "internal_score": 7},
]


def _search(args: SearchArgs, ctx: ToolContext) -> dict[str, Any]:
    return {"products": PRODUCTS}


def _price(args: IdArgs, ctx: ToolContext) -> dict[str, Any]:
    if args.product_id == "MN-HEA-0099":
        raise ConflictError("El producto MN-HEA-0099 está inactivo.", code="PRODUCT_INACTIVE")
    return {"product_id": args.product_id, "current_price": 179.9, "available": 4}


def _add(args: IdArgs, ctx: ToolContext) -> dict[str, Any]:
    return {"added": args.product_id}


SEARCH = ToolSpec(
    name="search_products",
    description="Busca productos por necesidad. Usala cuando el usuario describe lo que quiere comprar.",
    args_model=SearchArgs,
    handler=_search,
    model_fields=frozenset({"products", "product_id", "name", "brand", "current_price"}),
    read_only=True,
)
PRICE = ToolSpec(
    name="get_price_and_stock",
    description="Precio actual y stock de un producto. Usala antes de afirmar un precio o disponibilidad.",
    args_model=IdArgs,
    handler=_price,
    read_only=True,
)
ADD = ToolSpec(name="add_to_cart", description="Agrega un producto al carrito del usuario cuando lo pide explícitamente.", args_model=IdArgs, handler=_add)
ADMIN = ToolSpec(
    name="update_price_admin",
    description="Cambia el precio de un producto. Tool de administración, nunca para el asistente.",
    args_model=IdArgs,
    handler=_add,
    allowed_roles=frozenset({"admin"}),
)


def _reply(**fields: Any) -> str:
    return json.dumps({"intent": "inform", "message": "Listo.", **fields}, ensure_ascii=False)


RECOMMEND = _reply(
    intent="recommend",
    message="Te recomiendo los Aether Calm ANC: son cómodos y buenos para videollamadas.",
    recommended_product_ids=["MN-HEA-0003"],
)


def _agent(script: list[LLMResponse | LLMError], tools: list[ToolSpec] | None = None, **config: Any) -> tuple[ShoppingAgent, FakeLLM]:
    llm = FakeLLM(script)
    registry = build_registry(tools if tools is not None else [SEARCH, PRICE, ADD, ADMIN])
    return ShoppingAgent(llm, registry, AgentConfig(**config), sleep=lambda _s: None), llm


def _tool_messages(llm: FakeLLM, call_index: int) -> list[dict[str, Any]]:
    return [json.loads(m.content) for m in llm.calls[call_index]["messages"] if m.role == "tool"]


# ---------- Camino feliz ----------


def test_respuesta_directa_sin_tools(db_session: Session) -> None:
    agent, llm = _agent([FakeLLM.final(_reply(intent="out_of_scope", message="Solo puedo ayudarte con compras en MercaNova."))])

    result = agent.run_turn(db_session, SESSION, "Hola, ¿cómo estás? Contame un chiste.")

    assert result.stop_reason == "final" and not result.fallback
    assert result.intent == "out_of_scope"
    assert result.llm_calls == 1 and result.tools_used == []
    assert [m.role for m in recent_messages(db_session, SESSION, 1)] == ["user", "assistant"]


def test_una_tool_y_respuesta_estructurada(db_session: Session) -> None:
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "comfortable headphones", "max_price": 200}), FakeLLM.final(RECOMMEND)])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.recommended_product_ids == ["MN-HEA-0003"]
    assert result.tools_used == ["search_products"]
    assert result.llm_calls == 2 and result.input_tokens == 20


# En la fase de tools el modelo solo tiene que pedir una tool o decir LISTO; qwen a veces escribía ahí la respuesta
# entera (~300 tokens a 6 tokens/s en la GTX 1650) y la llamada cortaba a los 60 s. La respuesta final no se acota más (D-32).
def test_la_fase_de_tools_tiene_un_tope_de_tokens_menor_que_la_respuesta_final(db_session: Session) -> None:
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "comfortable headphones"}), FakeLLM.final("LISTO"), FakeLLM.final(RECOMMEND)])

    agent.run_turn(db_session, SESSION, NEED)

    assert [call["max_output_tokens"] for call in llm.calls] == [TOOL_PHASE_MAX_OUTPUT_TOKENS, TOOL_PHASE_MAX_OUTPUT_TOKENS, None]


def test_prosa_cortada_en_la_fase_de_tools_sigue_a_la_respuesta_final(db_session: Session) -> None:
    truncated = "Te recomiendo los Aether Calm ANC porque son cómodos, tienen cancelación de ruido y"  # cortada por el tope
    agent, _llm = _agent([FakeLLM.tool_call("search_products", {"query": "comfortable headphones"}), FakeLLM.final(truncated), FakeLLM.final(RECOMMEND)])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "final" and not result.fallback
    assert result.recommended_product_ids == ["MN-HEA-0003"]


def test_el_resultado_de_la_tool_llega_compactado_segun_sus_campos(db_session: Session) -> None:
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(RECOMMEND)])

    agent.run_turn(db_session, SESSION, NEED)

    payload = _tool_messages(llm, 1)[0]["result"]
    assert payload["products"][0] == {"product_id": "MN-HEA-0003", "name": "Aether Calm ANC", "brand": "Aether", "current_price": 179.9}


def test_varias_tools_encadenadas(db_session: Session) -> None:
    agent, llm = _agent(
        [
            FakeLLM.tool_call("search_products", {"query": "headphones"}),
            FakeLLM.tool_call("get_price_and_stock", {"product_id": "MN-HEA-0003"}, call_id="call-2"),
            FakeLLM.final(RECOMMEND),
        ]
    )

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.tools_used == ["search_products", "get_price_and_stock"]
    assert result.llm_calls == 3
    assert _tool_messages(llm, 2)[1]["result"]["available"] == 4


def test_el_modelo_solo_ve_tools_de_cliente(db_session: Session) -> None:
    agent, llm = _agent([FakeLLM.final(_reply())])

    agent.run_turn(db_session, SESSION, "¿Qué tenés?")

    names = [tool["function"]["name"] for tool in llm.calls[0]["tools"]]
    assert "update_price_admin" not in names
    assert set(names) == {"search_products", "get_price_and_stock"}


# ---------- Errores de tools: vuelven al modelo ----------


@pytest.mark.parametrize(
    ("name", "arguments", "code"),
    [
        ("create_order", {}, "UNKNOWN_TOOL"),
        ("get_price_and_stock", {"product_id": "auriculares"}, "INVALID_ARGUMENTS"),
        ("update_price_admin", {"product_id": "MN-HEA-0003"}, "FORBIDDEN_TOOL"),
        ("get_price_and_stock", {"product_id": "MN-HEA-0099"}, "PRODUCT_INACTIVE"),
    ],
)
def test_errores_de_tools_vuelven_como_tool_result(db_session: Session, name: str, arguments: dict, code: str) -> None:
    explanation = _reply(message="No pude consultar ese producto: está inactivo o no existe.")
    agent, llm = _agent([FakeLLM.tool_call(name, arguments), FakeLLM.final(explanation)])

    result = agent.run_turn(db_session, SESSION, "¿Cuánto sale?")

    tool_payload = _tool_messages(llm, 1)[0]
    assert tool_payload["code"] == code
    assert tool_payload["error"]
    assert result.stop_reason == "final"
    assert result.message.startswith("No pude consultar")


def test_tool_de_solo_lectura_se_reintenta_ante_error_transitorio(db_session: Session) -> None:
    calls = {"n": 0}

    def flaky(args: IdArgs, ctx: ToolContext) -> dict[str, Any]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database is locked")
        return {"product_id": args.product_id, "current_price": 10.0}

    spec = ToolSpec(name="get_price_and_stock", description=PRICE.description, args_model=IdArgs, handler=flaky, read_only=True)
    agent, llm = _agent([FakeLLM.tool_call("get_price_and_stock", {"product_id": "MN-HEA-0003"}), FakeLLM.final(_reply())], tools=[spec])

    agent.run_turn(db_session, SESSION, "¿Cuánto sale el MN-HEA-0003?")

    assert calls["n"] == 2
    assert "result" in _tool_messages(llm, 1)[0]


def test_tool_que_modifica_estado_nunca_se_reintenta(db_session: Session) -> None:
    calls = {"n": 0}

    def flaky_add(args: AddToCartArgs, ctx: ToolContext) -> dict[str, Any]:
        calls["n"] += 1
        raise RuntimeError("database is locked")

    spec = ToolSpec(name="add_to_cart", description=ADD.description, args_model=AddToCartArgs, handler=flaky_add, read_only=False)
    agent, llm = _agent([], tools=[spec])

    result = agent.run_turn(db_session, SESSION, "Agregá MN-HEA-0003 al carrito")

    assert calls["n"] == 1
    assert not llm.calls
    assert not result.cart_updated
    assert "Revisá el carrito" in result.message


@pytest.mark.parametrize("message", ["¿Cómo agrego el Aether al carrito?", "Incluí el Aether Calm ANC"])
def test_modelo_no_puede_agregar_sin_un_pedido_explicito(db_session: Session, message: str) -> None:
    agent, _ = _agent([FakeLLM.tool_call("add_to_cart", {"product_id": "MN-HEA-0003"})])

    result = agent.run_turn(db_session, SESSION, message)

    assert not result.cart_updated
    assert "No se modificó el carrito" in result.message


# ---------- Stop conditions y fallback ----------


def test_limite_de_pasos_corta_con_mensaje_honesto(db_session: Session) -> None:
    script = [FakeLLM.tool_call("search_products", {"query": f"q{i}"}, call_id=f"c{i}") for i in range(10)]
    agent, llm = _agent(script, max_steps=3)

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "max_steps" and result.fallback
    assert result.message == prompts.FALLBACK_STOPPED
    assert result.recommended_product_ids == []
    assert len(llm.calls) == 3


def test_timeout_del_turno(db_session: Session) -> None:
    now = {"t": 0.0}

    class SlowLLM(FakeLLM):
        def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
            now["t"] += 40.0
            return super().chat(messages, **kwargs)

    llm = SlowLLM([FakeLLM.tool_call("search_products", {"query": f"q{i}"}, call_id=f"c{i}") for i in range(5)])
    agent = ShoppingAgent(llm, build_registry([SEARCH]), AgentConfig(turn_timeout_seconds=100), clock=lambda: now["t"], sleep=lambda _s: None)

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "timeout"
    assert len(llm.calls) == 3  # 0 s, 40 s, 80 s; a los 120 s ya no queda tiempo
    assert llm.calls[2]["timeout_seconds"] == 20  # cada llamada recibe el tiempo que queda del turno


def test_tope_de_tokens(db_session: Session) -> None:
    script = [FakeLLM.tool_call("search_products", {"query": f"q{i}"}, call_id=f"c{i}", tokens=3000) for i in range(5)]
    agent, llm = _agent(script, max_tokens=10000)

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "max_tokens"
    assert len(llm.calls) == 2


def test_fallback_si_el_llm_falla(db_session: Session) -> None:
    agent, _ = _agent([LLMError("No se pudo conectar con Ollama")])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "llm_error" and result.fallback
    assert result.message == prompts.FALLBACK_LLM_UNAVAILABLE
    history = recent_messages(db_session, SESSION, 1)
    assert history[-1].content == prompts.FALLBACK_LLM_UNAVAILABLE


# ---------- Respuesta final: formato, IDs e idioma en código ----------


def test_listo_en_el_loop_dispara_la_llamada_final_estructurada(db_session: Session) -> None:
    agent, llm = _agent(
        [FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(prompts.DONE_SIGNAL), FakeLLM.final(RECOMMEND)]
    )

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.recommended_product_ids == ["MN-HEA-0003"]
    final_call = llm.calls[2]
    assert final_call["response_schema"] is not None and final_call["tools"] is None
    assert final_call["messages"][0].content == prompts.SYSTEM_PROMPT  # el system no cambia: se reutiliza la caché
    assert "Ahora escribí la respuesta" in final_call["messages"][-1].content
    assert "no es válida" not in final_call["messages"][-1].content  # es el camino normal, no una corrección


def test_json_valido_en_el_loop_ahorra_la_llamada_final(db_session: Session) -> None:
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(RECOMMEND)])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.llm_calls == 2
    assert all(call["response_schema"] is None for call in llm.calls)


def test_respuesta_final_invalida_se_reintenta_una_vez_pidiendo_el_formato(db_session: Session) -> None:
    agent, llm = _agent(
        [FakeLLM.final(prompts.DONE_SIGNAL), FakeLLM.final('{"message": "falta intent"}'), FakeLLM.final(_reply(intent="out_of_scope", message="Solo ayudo con compras."))]
    )

    result = agent.run_turn(db_session, SESSION, "Hola")

    assert result.stop_reason == "final"
    assert result.llm_calls == 3
    assert llm.calls[2]["response_schema"] is not None
    assert "no es válida" in llm.calls[2]["messages"][-1].content


def test_json_invalido_dos_veces_usa_el_fallback(db_session: Session) -> None:
    agent, _ = _agent([FakeLLM.final("texto libre"), FakeLLM.final("sigue sin ser JSON"), FakeLLM.final("tampoco")])

    result = agent.run_turn(db_session, SESSION, "Hola")

    assert result.stop_reason == "invalid_output"
    assert result.message == prompts.FALLBACK_INVALID_OUTPUT


def test_intent_recommend_sin_ids_se_corrige(db_session: Session) -> None:
    bad = _reply(intent="recommend", message="Te recomiendo los Aether Calm ANC.")
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(bad), FakeLLM.final(RECOMMEND)])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.recommended_product_ids == ["MN-HEA-0003"]
    assert "recommended_product_ids" in llm.calls[2]["messages"][-1].content


def test_recomienda_en_el_texto_con_otro_intent_y_sin_ids_se_corrige(db_session: Session) -> None:
    sneaky = _reply(intent="inform", message="Te recomiendo el NovaTech Voice Pro para tus llamadas.")
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(sneaky), FakeLLM.final(RECOMMEND)])

    agent.run_turn(db_session, SESSION, NEED)

    assert "MN-HEA-0011" in llm.calls[2]["messages"][-1].content


def test_respuesta_en_ingles_a_un_usuario_en_espanol_se_reintenta(db_session: Session) -> None:
    english = _reply(intent="recommend", message="I recommend the Aether Calm ANC headphones for your video calls.", recommended_product_ids=["MN-HEA-0003"])
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(english), FakeLLM.final(RECOMMEND)])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.message.startswith("Te recomiendo")
    assert "español" in llm.calls[2]["messages"][-1].content


def test_si_sigue_en_ingles_se_entrega_igual(db_session: Session) -> None:
    english = _reply(intent="recommend", message="I recommend the Aether Calm ANC headphones for your calls.", recommended_product_ids=["MN-HEA-0003"])
    agent, llm = _agent(
        [FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(english), FakeLLM.final(english), FakeLLM.final(english)]
    )

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "final"
    assert result.recommended_product_ids == ["MN-HEA-0003"]
    assert llm.remaining == 0  # loop + llamada final + una sola corrección: no insiste más


def test_ids_inventados_con_formato_valido_no_llegan_al_usuario(db_session: Session) -> None:
    invented = _reply(intent="recommend", message="Te recomiendo los Sony MDR-7506.", recommended_product_ids=["MN-HEA-0099"])
    agent, llm = _agent([FakeLLM.final(prompts.DONE_SIGNAL), FakeLLM.final(invented), FakeLLM.final(invented)])

    result = agent.run_turn(db_session, SESSION, NEED)

    assert result.stop_reason == "invalid_output" and result.fallback
    assert result.recommended_product_ids == []
    assert "MN-HEA-0099" in llm.calls[2]["messages"][-1].content


def test_ids_del_turno_anterior_son_validos_sin_volver_a_buscar(db_session: Session) -> None:
    db_session.commit()
    agent, _ = _agent(
        [
            FakeLLM.tool_call("search_products", {"query": "headphones"}),
            FakeLLM.final(RECOMMEND),
            FakeLLM.final(_reply(intent="recommend", message="Sí, el primero es el Aether Calm ANC: te lo recomiendo.", recommended_product_ids=["MN-HEA-0003"])),
        ]
    )
    agent.run_turn(db_session, SESSION, NEED)

    result = agent.run_turn(db_session, SESSION, "¿El primero sirve para trabajar?")

    assert result.stop_reason == "final"
    assert result.recommended_product_ids == ["MN-HEA-0003"]


# ---------- Estado, eventos y logs ----------


def test_el_segundo_turno_lleva_historial_y_resumen_de_productos(db_session: Session) -> None:
    db_session.commit()
    agent, llm = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(RECOMMEND), FakeLLM.final(_reply(message="Listo."))])
    agent.run_turn(db_session, SESSION, NEED)

    agent.run_turn(db_session, SESSION, "¿Cuánto cuesta el primero?")

    second_turn = llm.calls[2]["messages"]
    assert "1) MN-HEA-0003 — Aether Calm ANC" in second_turn[1].content
    assert [m.role for m in second_turn[2:]] == ["user", "assistant", "user"]
    assert second_turn[-1].content == "¿Cuánto cuesta el primero?"


def test_emite_eventos_de_progreso_en_orden(db_session: Session) -> None:
    events: list[AgentEvent] = []
    agent, _ = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(RECOMMEND)])

    agent.run_turn(db_session, SESSION, NEED, on_event=events.append)

    assert [(e.type, e.label) for e in events] == [
        ("thinking", "Pensando…"),
        ("tool_started", "Buscando productos…"),
        ("tool_finished", "Buscando productos…"),
        ("thinking", "Pensando…"),
        ("final", "Listo"),
    ]


def test_un_callback_de_eventos_roto_no_rompe_el_turno(db_session: Session) -> None:
    def broken(_event: AgentEvent) -> None:
        raise RuntimeError("el socket se cerró")

    agent, _ = _agent([FakeLLM.final(_reply())])

    assert agent.run_turn(db_session, SESSION, "Hola", on_event=broken).stop_reason == "final"


def test_cada_paso_se_loguea_con_el_run_id_del_turno(db_session: Session, caplog: pytest.LogCaptureFixture) -> None:
    agent, _ = _agent([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final(RECOMMEND)])

    with caplog.at_level(logging.INFO, logger="mercanova.agent"):
        result = agent.run_turn(db_session, SESSION, NEED)

    events = [(record.event, record.fields.get("run_id")) for record in caplog.records if hasattr(record, "event")]
    assert [name for name, _ in events] == ["turn_started", "llm_call", "tool_call", "llm_call", "turn_finished"]
    assert {run_id for _, run_id in events} == {result.run_id}
    assert all(SESSION not in json.dumps(record.fields, default=str) for record in caplog.records if hasattr(record, "fields"))


def test_mensaje_vacio_no_se_procesa(db_session: Session) -> None:
    agent, _ = _agent([])

    with pytest.raises(ValueError):
        agent.run_turn(db_session, SESSION, "   ")
