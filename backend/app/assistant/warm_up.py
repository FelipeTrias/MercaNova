"""Precarga del asistente al arrancar el backend (D-32).

En la GTX 1650 la primera pregunta después de levantar el stack fallaba o tardaba ~150 s contra ~40 s de las
siguientes, por tres costos que se pagaban en esa pregunta:
1. cargar qwen en memoria (~40-80 s) → `warm_up_llm`;
2. leer el system prompt y los schemas de las tools (~1500 tokens) sin caché → `prime_prompt_cache`;
3. cargar bge-m3 para la búsqueda (~45 s) → `warm_up_embeddings`.

Corre en un hilo aparte y en ese orden (cargar bge-m3 antes que qwen hacía que Ollama lo desalojara). Nada de esto
lanza: si Ollama no está, la app arranca igual y la primera pregunta paga la carga.
"""

import logging

from app.assistant import prompts
from app.assistant.llm_client import LLMClient, LLMError, LLMMessage, create_llm_client
from app.assistant.llm_ollama import WARM_UP_TIMEOUT_SECONDS, warm_up_llm
from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolRegistry
from app.config import Settings
from app.ollama_models import wait_for_models
from app.rag.ingest import warm_up_embeddings

logger = logging.getLogger("mercanova.warm_up")

# Un token alcanza: lo que interesa es que Ollama procese (y guarde en caché) el prefijo, no la respuesta.
PRIME_MAX_OUTPUT_TOKENS = 1
PRIME_USER_MESSAGE = "Hola"


# Manda el mismo prefijo que el agente (system prompt + tools) para que quede en la caché de Ollama.
def prime_prompt_cache(llm: LLMClient, registry: ToolRegistry) -> bool:
    """Devuelve True si el modelo respondió. El prefijo tiene que ser idéntico al del agente para que se reutilice."""
    messages = [LLMMessage(role="system", content=prompts.SYSTEM_PROMPT), LLMMessage(role="user", content=PRIME_USER_MESSAGE)]
    try:
        llm.chat(messages, tools=registry.schemas_for("customer"), timeout_seconds=WARM_UP_TIMEOUT_SECONDS, max_output_tokens=PRIME_MAX_OUTPUT_TOKENS)
    except LLMError as error:
        logger.warning("No se pudo precargar el prompt del asistente: %s", error)
        return False
    logger.info("Prompt del asistente en caché.")
    return True


# Espera a que el modelo esté descargado: en un clone limpio ollama-init tarda ~26 min (D-41).
def _model_ready(settings: Settings, model: str) -> bool:
    return wait_for_models(settings.ollama_base_url, [model], timeout_seconds=settings.ollama_models_wait_seconds)


# Punto de entrada del hilo de precarga (main.py).
def warm_up_assistant(settings: Settings) -> None:
    """Carga el modelo de chat, su prompt y el modelo de embeddings, en ese orden, cuando ya están descargados."""
    chat_ready = settings.llm_provider != "ollama" or _model_ready(settings, settings.llm_model)
    if chat_ready and warm_up_llm(settings):
        prime_prompt_cache(create_llm_client(settings), build_registry())
    if _model_ready(settings, settings.embedding_model):
        warm_up_embeddings()
