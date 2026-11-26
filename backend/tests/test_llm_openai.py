"""Tests de OpenAIClient con el HTTP simulado (httpx2.MockTransport): no hay API key real."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.assistant.llm_client import LLMError, LLMMessage, ToolCall
from app.assistant.llm_openai import OpenAIClient

Handler = Callable[[httpx2.Request], httpx2.Response]


def _completion(message: dict[str, Any]) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": "gpt-4o-mini",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 20, "total_tokens": 110},
        },
    )


def _client(handler: Handler) -> OpenAIClient:
    return OpenAIClient(
        model="gpt-4o-mini",
        api_key="sk-test-no-real",
        timeout_seconds=20,
        base_url="https://openai-test.local/v1",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def test_respuesta_normal_con_tokens() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return _completion({"role": "assistant", "content": "¡Hola!"})

    response = _client(handler).chat([LLMMessage(role="user", content="hola")])

    assert response.content == "¡Hola!"
    assert (response.input_tokens, response.output_tokens) == (90, 20)
    assert sent[0]["model"] == "gpt-4o-mini"
    assert sent[0]["temperature"] == 0.0


def test_tool_call_con_argumentos_string() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return _completion(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": "call_abc", "type": "function", "function": {"name": "get_price_and_stock", "arguments": '{"product_id": "MN-HEA-0003"}'}}],
            }
        )

    response = _client(handler).chat([LLMMessage(role="user", content="precio del MN-HEA-0003")], tools=[{"type": "function", "function": {"name": "get_price_and_stock"}}])

    assert response.content == ""
    assert response.tool_calls[0].id == "call_abc"
    assert response.tool_calls[0].parsed_arguments() == {"product_id": "MN-HEA-0003"}


def test_historial_con_tools_y_structured_output_se_traducen() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return _completion({"role": "assistant", "content": '{"message": "ok"}'})

    _client(handler).chat(
        [
            LLMMessage(role="user", content="auriculares"),
            LLMMessage(role="assistant", tool_calls=[ToolCall(id="call_1", name="search_products", arguments={"query": "headphones"})]),
            LLMMessage(role="tool", tool_call_id="call_1", name="search_products", content='{"result": []}'),
        ],
        response_schema={"type": "object"},
    )

    messages = sent[0]["messages"]
    assert messages[1]["tool_calls"][0]["function"]["arguments"] == '{"query": "headphones"}'
    assert messages[2] == {"role": "tool", "tool_call_id": "call_1", "content": '{"result": []}'}
    assert sent[0]["response_format"]["type"] == "json_schema"


@pytest.mark.parametrize(
    ("status", "retryable", "message"),
    [(401, False, "OPENAI_API_KEY inválida"), (404, False, "no encontró el modelo"), (429, True, "límite de uso"), (500, True, "error 500"), (400, False, "error 400")],
)
def test_errores_http_se_clasifican(status: int, retryable: bool, message: str) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json={"error": {"message": "boom", "type": "x", "code": None}})

    with pytest.raises(LLMError, match=message) as error:
        _client(handler).chat([LLMMessage(role="user", content="hola")])

    assert error.value.retryable is retryable


def test_timeout_y_conexion_son_transitorios() -> None:
    def timeout(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timeout", request=request)

    def refused(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    with pytest.raises(LLMError, match="no respondió") as slow:
        _client(timeout).chat([LLMMessage(role="user", content="hola")])
    with pytest.raises(LLMError, match="No se pudo conectar") as down:
        _client(refused).chat([LLMMessage(role="user", content="hola")])

    assert slow.value.retryable and down.value.retryable


def test_sin_api_key_falla_con_mensaje_claro() -> None:
    with pytest.raises(LLMError, match="Falta OPENAI_API_KEY") as error:
        OpenAIClient(model="gpt-4o-mini", api_key="", timeout_seconds=20)

    assert not error.value.retryable
