"""Tests del contrato LLMClient, del FakeLLM y del structured output del asistente."""

import pytest
from pydantic import ValidationError

from app.assistant.llm_client import LLMClient, LLMError, LLMMessage, ToolCall
from app.assistant.schemas import AssistantReply
from tests.fakes import FakeLLM


def test_fake_llm_cumple_la_interfaz_llm_client() -> None:
    assert isinstance(FakeLLM([]), LLMClient)


def test_fake_llm_devuelve_el_guion_en_orden_y_registra_llamadas() -> None:
    llm = FakeLLM([FakeLLM.tool_call("search_products", {"query": "headphones"}), FakeLLM.final("listo")])

    first = llm.chat([LLMMessage(role="user", content="auriculares")])
    second = llm.chat([LLMMessage(role="user", content="auriculares")], response_schema={"type": "object"})

    assert first.tool_calls[0].name == "search_products"
    assert second.content == "listo"
    assert second.total_tokens == 20
    assert llm.calls[1]["response_schema"] == {"type": "object"}
    assert llm.remaining == 0


def test_fake_llm_puede_simular_fallas_para_probar_retry() -> None:
    llm = FakeLLM([LLMError("timeout de Ollama"), FakeLLM.final("ok")])

    with pytest.raises(LLMError) as error:
        llm.chat([])

    assert error.value.retryable
    assert llm.chat([]).content == "ok"


def test_fake_llm_avisa_si_el_agente_lo_llama_de_mas() -> None:
    with pytest.raises(AssertionError, match="sin respuestas"):
        FakeLLM([]).chat([])


@pytest.mark.parametrize(("arguments", "expected"), [({"q": 1}, {"q": 1}), ('{"q": 1}', {"q": 1}), ("", {})])
def test_tool_call_normaliza_argumentos(arguments: dict | str, expected: dict) -> None:
    assert ToolCall(id="1", name="search_products", arguments=arguments).parsed_arguments() == expected


@pytest.mark.parametrize("arguments", ["{roto", "[1]"])
def test_tool_call_rechaza_argumentos_que_no_son_objeto(arguments: str) -> None:
    with pytest.raises(ValueError):
        ToolCall(id="1", name="search_products", arguments=arguments).parsed_arguments()


def test_assistant_reply_valido() -> None:
    reply = AssistantReply.model_validate_json(
        '{"intent": "recommend", "message": "Te recomiendo estos", "recommended_product_ids": ["MN-HEA-0001", "MN-HEA-0002"]}'
    )

    assert reply.recommended_product_ids == ["MN-HEA-0001", "MN-HEA-0002"]
    assert not reply.needs_clarification


@pytest.mark.parametrize(
    "payload",
    [
        '{"intent": "out_of_scope", "message": "Solo puedo ayudarte con compras en MercaNova."}',
        '{"intent": "clarify", "message": "¿Para qué lo vas a usar?", "needs_clarification": true, "clarification_question": "¿Para qué lo vas a usar?"}',
        '{"intent": "compare", "message": "Comparación", "compare_product_ids": ["MN-HEA-0001", "MN-HEA-0002"]}',
        '{"intent": "inform", "message": "El MN-HEA-0001 sale USD 100."}',
    ],
)
def test_assistant_reply_acepta_cada_intent_bien_formado(payload: str) -> None:
    AssistantReply.model_validate_json(payload)


@pytest.mark.parametrize(
    "payload",
    [
        '{"intent": "inform", "message": "x", "recommended_product_ids": ["auriculares"]}',
        '{"intent": "inform", "message": "x", "compare_product_ids": ["MN-HEA-0001"]}',
        '{"intent": "inform", "message": "x", "needs_clarification": true}',
        '{"intent": "inform", "message": "x", "price": 10}',
        '{"intent": "inform", "message": ""}',
        '{"message": "Te recomiendo el Aether"}',
        '{"intent": "recommend", "message": "Te recomiendo el Aether Calm"}',
        '{"intent": "compare", "message": "Comparo", "compare_product_ids": []}',
        '{"intent": "clarify", "message": "¿Qué uso?"}',
    ],
)
def test_assistant_reply_rechaza_salidas_invalidas(payload: str) -> None:
    with pytest.raises(ValidationError):
        AssistantReply.model_validate_json(payload)
