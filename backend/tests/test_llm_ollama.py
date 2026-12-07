"""Tests de OllamaClient con el HTTP simulado (httpx.MockTransport): sin red ni Ollama real."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.assistant.llm_client import LLMError, LLMMessage, RetryingLLMClient, ToolCall
from app.assistant.llm_ollama import OLLAMA_NUM_CTX, OllamaClient, warm_up_llm
from app.config import Settings

Handler = Callable[[httpx.Request], httpx.Response]
SEARCH_TOOL = {"type": "function", "function": {"name": "search_products", "description": "Busca productos.", "parameters": {"type": "object"}}}


def _ok(message: dict[str, Any], prompt_tokens: int = 120, output_tokens: int = 30) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "qwen2.5:7b",
            "created_at": "2026-11-26T12:00:00Z",
            "message": message,
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": prompt_tokens,
            "eval_count": output_tokens,
        },
    )


def _client(handler: Handler, timeout: float = 30) -> OllamaClient:
    return OllamaClient(model="qwen2.5:7b", base_url="http://ollama-test:11434", timeout_seconds=timeout, transport=httpx.MockTransport(handler))


def test_respuesta_normal_con_tokens_y_latencia() -> None:
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return _ok({"role": "assistant", "content": "¡Hola! ¿Qué estás buscando?"})

    response = _client(handler).chat([LLMMessage(role="system", content="Sos el asistente."), LLMMessage(role="user", content="hola")])

    assert response.content == "¡Hola! ¿Qué estás buscando?"
    assert response.tool_calls == []
    assert (response.input_tokens, response.output_tokens, response.total_tokens) == (120, 30, 150)
    assert response.latency_ms >= 0
    body = requests[0]
    assert body["model"] == "qwen2.5:7b"
    assert body["stream"] is False
    assert body["options"]["num_ctx"] == OLLAMA_NUM_CTX
    assert body["options"]["num_predict"] == 400  # tope de tokens de salida (D-22)
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_tool_call_se_normaliza_con_id_y_argumentos() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["tools"][0]["function"]["name"] == "search_products"
        return _ok(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": "search_products", "arguments": {"query": "headphones", "max_price": 200}}}],
            }
        )

    response = _client(handler).chat([LLMMessage(role="user", content="auriculares hasta 200")], tools=[SEARCH_TOOL])

    assert len(response.tool_calls) == 1
    call = response.tool_calls[0]
    assert (call.id, call.name) == ("call_1", "search_products")
    assert call.parsed_arguments() == {"query": "headphones", "max_price": 200}


def test_historial_con_tools_se_traduce_al_formato_de_ollama() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.extend(json.loads(request.content)["messages"])
        return _ok({"role": "assistant", "content": "listo"})

    _client(handler).chat(
        [
            LLMMessage(role="user", content="auriculares"),
            LLMMessage(role="assistant", tool_calls=[ToolCall(id="call_1", name="search_products", arguments='{"query": "headphones"}')]),
            LLMMessage(role="tool", name="search_products", tool_call_id="call_1", content='{"result": []}'),
        ]
    )

    assert sent[1]["tool_calls"] == [{"function": {"name": "search_products", "arguments": {"query": "headphones"}}}]
    assert sent[2] == {"role": "tool", "content": '{"result": []}', "tool_name": "search_products"}


def test_argumentos_rotos_en_el_historial_no_rompen_la_llamada() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.extend(json.loads(request.content)["messages"])
        return _ok({"role": "assistant", "content": "listo"})

    _client(handler).chat(
        [
            LLMMessage(role="user", content="auriculares"),
            LLMMessage(role="assistant", tool_calls=[ToolCall(id="call_1", name="search_products", arguments="{json roto")]),
            LLMMessage(role="tool", name="search_products", content='{"error": "Argumentos inválidos"}'),
        ]
    )

    assert sent[1]["tool_calls"] == [{"function": {"name": "search_products", "arguments": {}}}]


def test_response_schema_se_manda_como_format() -> None:
    schema = {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["format"] == schema
        return _ok({"role": "assistant", "content": '{"message": "hola"}'})

    assert _client(handler).chat([LLMMessage(role="user", content="hola")], response_schema=schema).content == '{"message": "hola"}'


def test_timeout_es_error_transitorio_con_mensaje_accionable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(LLMError, match="no respondió en 30 s") as error:
        _client(handler).chat([LLMMessage(role="user", content="hola")])

    assert error.value.retryable


def test_ollama_caido_es_error_transitorio_con_mensaje_accionable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(LLMError, match="No se pudo conectar con Ollama en http://ollama-test:11434") as error:
        _client(handler).chat([LLMMessage(role="user", content="hola")])

    assert error.value.retryable


def test_modelo_no_descargado_no_se_reintenta_y_dice_como_instalarlo() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": 'model "qwen2.5:7b" not found, try pulling it first'})

    with pytest.raises(LLMError, match="ollama pull qwen2.5:7b") as error:
        _client(handler).chat([LLMMessage(role="user", content="hola")])

    assert not error.value.retryable


# Carga en frío: qwen tarda ~78 s en cargarse en la GTX 1650 y el timeout por llamada es 60 s, así que la primera
# pregunta después de levantar el stack fallaba. El modelo se precarga al arrancar y queda cargado (keep_alive).
def test_chat_pide_mantener_el_modelo_cargado() -> None:
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return _ok({"role": "assistant", "content": "hola"})

    client = OllamaClient(model="qwen2.5:7b", base_url="http://ollama-test:11434", timeout_seconds=30, transport=httpx.MockTransport(handler), keep_alive="24h")
    client.chat([LLMMessage(role="user", content="hola")])

    assert requests[0]["keep_alive"] == "24h"


def test_tope_de_tokens_por_llamada_reemplaza_al_del_cliente() -> None:
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return _ok({"role": "assistant", "content": "LISTO"})

    client = _client(handler)
    client.chat([LLMMessage(role="user", content="hola")], max_output_tokens=128)
    client.chat([LLMMessage(role="user", content="hola")])

    assert [r["options"]["num_predict"] for r in requests] == [128, 400]


def test_warm_up_carga_el_modelo_con_el_mismo_contexto_sin_generar() -> None:
    requests: list[tuple[str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"model": "qwen2.5:7b", "created_at": "2026-12-06T12:00:00Z", "response": "", "done": True, "done_reason": "load"})

    client = OllamaClient(model="qwen2.5:7b", base_url="http://ollama-test:11434", timeout_seconds=30, transport=httpx.MockTransport(handler), keep_alive="24h")
    seconds = client.warm_up(timeout_seconds=300)

    path, body = requests[0]
    assert path == "/api/generate"
    assert body["model"] == "qwen2.5:7b"
    assert not body.get("prompt")  # sin prompt: Ollama solo carga el modelo
    assert body["options"]["num_ctx"] == OLLAMA_NUM_CTX  # con otro num_ctx, Ollama lo recarga en la primera pregunta
    assert body["keep_alive"] == "24h"
    assert seconds >= 0


def test_warm_up_con_ollama_caido_lanza_error_accionable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(LLMError, match="No se pudo conectar con Ollama"):
        _client(handler).warm_up(timeout_seconds=5)


def test_precarga_al_arrancar_usa_la_configuracion_y_no_rompe_si_falla() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        raise httpx.ConnectError("connection refused", request=request)

    transport = httpx.MockTransport(handler)
    ollama_settings = Settings(llm_provider="ollama", ollama_base_url="http://ollama-test:11434", llm_keep_alive="24h")
    openai_settings = Settings(llm_provider="openai")

    assert warm_up_llm(ollama_settings, transport=transport) is False  # Ollama caído: se loguea y la app arranca igual
    assert warm_up_llm(openai_settings, transport=transport) is False  # OpenAI no necesita precarga
    assert calls == ["/api/generate"]


def test_error_500_es_transitorio_y_400_no() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "out of memory"})

    def bad_request(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid format schema"})

    with pytest.raises(LLMError) as transient:
        _client(server_error).chat([LLMMessage(role="user", content="hola")])
    with pytest.raises(LLMError) as permanent:
        _client(bad_request).chat([LLMMessage(role="user", content="hola")])

    assert transient.value.retryable
    assert not permanent.value.retryable


def test_retry_termina_bien_despues_de_una_falla_transitoria() -> None:
    attempts = {"count": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.ConnectError("connection refused", request=request)
        return _ok({"role": "assistant", "content": "hola"})

    client = RetryingLLMClient(_client(flaky), max_attempts=3, sleep=lambda _seconds: None)

    assert client.chat([LLMMessage(role="user", content="hola")]).content == "hola"
    assert attempts["count"] == 2


def test_retry_agotado_propaga_el_ultimo_error() -> None:
    attempts = {"count": 0}

    def always_timeout(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        raise httpx.ReadTimeout("timeout", request=request)

    client = RetryingLLMClient(_client(always_timeout), max_attempts=3, sleep=lambda _seconds: None)

    with pytest.raises(LLMError, match="no respondió"):
        client.chat([LLMMessage(role="user", content="hola")])
    assert attempts["count"] == 3


@pytest.mark.parametrize(("kwargs", "message"), [({"model": " "}, "LLM_MODEL"), ({"base_url": ""}, "OLLAMA_BASE_URL"), ({"timeout_seconds": 0}, "timeout")])
def test_configuracion_invalida_falla_al_crear_el_cliente(kwargs: dict[str, Any], message: str) -> None:
    params: dict[str, Any] = {"model": "qwen2.5:7b", "base_url": "http://localhost:11434", "timeout_seconds": 30, **kwargs}
    with pytest.raises(ValueError, match=message):
        OllamaClient(**params)
