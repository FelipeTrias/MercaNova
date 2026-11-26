"""Tests del envoltorio RetryingLLMClient y de la factory create_llm_client."""

import pytest

from app.assistant.llm_client import LLMClient, LLMError, LLMMessage, RetryingLLMClient, create_llm_client
from app.assistant.llm_ollama import OllamaClient
from app.config import Settings
from tests.fakes import FakeLLM

MESSAGES = [LLMMessage(role="user", content="hola")]


def test_reintenta_fallas_transitorias_con_backoff_exponencial() -> None:
    waits: list[float] = []
    llm = FakeLLM([LLMError("timeout"), LLMError("timeout"), FakeLLM.final("ok")])

    response = RetryingLLMClient(llm, max_attempts=3, base_delay_seconds=0.5, sleep=waits.append).chat(MESSAGES)

    assert response.content == "ok"
    assert waits == [0.5, 1.0]


def test_corta_al_llegar_al_maximo_de_intentos() -> None:
    llm = FakeLLM([LLMError("caído 1"), LLMError("caído 2"), LLMError("caído 3"), FakeLLM.final("no debería llegar")])

    with pytest.raises(LLMError, match="caído 3"):
        RetryingLLMClient(llm, max_attempts=3, sleep=lambda _s: None).chat(MESSAGES)

    assert llm.remaining == 1


def test_no_reintenta_errores_no_transitorios() -> None:
    llm = FakeLLM([LLMError("modelo inexistente", retryable=False), FakeLLM.final("no debería llegar")])

    with pytest.raises(LLMError, match="modelo inexistente"):
        RetryingLLMClient(llm, max_attempts=3, sleep=lambda _s: None).chat(MESSAGES)

    assert llm.remaining == 1


def test_pasa_tools_schema_y_timeout_al_cliente_envuelto() -> None:
    llm = FakeLLM([FakeLLM.final("ok")])

    RetryingLLMClient(llm).chat(MESSAGES, tools=[{"type": "function"}], response_schema={"type": "object"}, timeout_seconds=12)

    assert llm.calls[0]["tools"] == [{"type": "function"}]
    assert llm.calls[0]["response_schema"] == {"type": "object"}
    assert llm.calls[0]["timeout_seconds"] == 12


def test_el_envoltorio_cumple_la_interfaz() -> None:
    assert isinstance(RetryingLLMClient(FakeLLM([])), LLMClient)
    with pytest.raises(ValueError):
        RetryingLLMClient(FakeLLM([]), max_attempts=0)


def test_factory_arma_ollama_con_retry_segun_settings() -> None:
    client = create_llm_client(Settings(llm_provider="ollama", llm_model="qwen2.5:3b", llm_max_attempts=2, llm_timeout_seconds=45))

    assert isinstance(client, RetryingLLMClient)
    assert isinstance(client.inner, OllamaClient)
    assert (client.model, client.max_attempts, client.inner.timeout_seconds) == ("qwen2.5:3b", 2, 45)


def test_factory_openai_sin_api_key_falla_claro() -> None:
    with pytest.raises(LLMError, match="Falta OPENAI_API_KEY"):
        create_llm_client(Settings(llm_provider="openai", openai_api_key=""))
