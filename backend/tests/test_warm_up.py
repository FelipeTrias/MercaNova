"""Precarga del asistente al arrancar (D-32): modelo de chat, caché del prompt y embeddings, sin romper el arranque."""

import pytest

from app.assistant import prompts, warm_up
from app.assistant.llm_client import LLMError
from app.assistant.tools import build_registry, model_tool_schemas
from app.assistant.warm_up import PRIME_MAX_OUTPUT_TOKENS, prime_prompt_cache
from app.config import Settings
from tests.fakes import FakeLLM


# La primera pregunta después de arrancar tardaba ~150 s contra ~40 s de la segunda: Ollama tenía que leer el system
# prompt y los schemas de las tools (~1500 tokens) sin caché. La precarga los deja en la caché del prefijo.
def test_prime_manda_el_mismo_prefijo_que_el_agente_y_genera_casi_nada() -> None:
    llm = FakeLLM([FakeLLM.final("")])
    registry = build_registry()

    assert prime_prompt_cache(llm, registry) is True

    call = llm.calls[0]
    assert call["messages"][0].role == "system"
    assert call["messages"][0].content == prompts.SYSTEM_PROMPT
    assert call["tools"] == model_tool_schemas(registry)
    assert call["max_output_tokens"] == PRIME_MAX_OUTPUT_TOKENS


def test_prime_con_el_modelo_caido_no_rompe_el_arranque() -> None:
    llm = FakeLLM([LLMError("Ollama no responde")])

    assert prime_prompt_cache(llm, build_registry()) is False


def _record_warm_up(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Reemplaza los pasos de la precarga por registros."""
    steps: list[str] = []

    def wait(_base_url: str, models: list[str], *, warn_after_seconds: float) -> None:
        steps.append(f"wait {models[0]} {warn_after_seconds:.0f}")

    monkeypatch.setattr(warm_up, "wait_for_models", wait)
    monkeypatch.setattr(warm_up, "warm_up_llm", lambda _settings: steps.append("llm") or True)
    monkeypatch.setattr(warm_up, "create_llm_client", lambda _settings: FakeLLM([]))
    monkeypatch.setattr(warm_up, "prime_prompt_cache", lambda _llm, _registry: steps.append("prime") or True)
    monkeypatch.setattr(warm_up, "warm_up_embeddings", lambda: steps.append("embeddings") or True)
    return steps


# Clone limpio: la precarga arrancaba antes de que ollama-init bajara los modelos y se rendía (D-41). Ahora espera
# cada modelo todo lo que haga falta (la segunda prueba tardó 92 min en bajarlos).
def test_precarga_espera_cada_modelo_antes_de_cargarlo(monkeypatch: pytest.MonkeyPatch) -> None:
    steps = _record_warm_up(monkeypatch)

    warm_up.warm_up_assistant(Settings(llm_provider="ollama", llm_model="qwen2.5:7b", embedding_model="bge-m3", ollama_models_warn_seconds=900))

    assert steps == ["wait qwen2.5:7b 900", "llm", "prime", "wait bge-m3 900", "embeddings"]


def test_con_openai_no_espera_el_modelo_de_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    steps = _record_warm_up(monkeypatch)

    warm_up.warm_up_assistant(Settings(llm_provider="openai", embedding_model="bge-m3"))

    assert steps == ["llm", "prime", "wait bge-m3 1800", "embeddings"]
