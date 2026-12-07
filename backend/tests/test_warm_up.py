"""Precarga del asistente al arrancar (D-32): modelo de chat, caché del prompt y embeddings, sin romper el arranque."""

from app.assistant import prompts
from app.assistant.llm_client import LLMError
from app.assistant.tools import build_registry, model_tool_schemas
from app.assistant.warm_up import PRIME_MAX_OUTPUT_TOKENS, prime_prompt_cache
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
