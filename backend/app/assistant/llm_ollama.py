"""Implementación de LLMClient sobre Ollama local (proveedor por defecto, D-03 y D-20)."""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import httpx
import ollama

from app.assistant.llm_client import LLMError, LLMMessage, LLMResponse, ToolCall

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("mercanova.llm")

# Contexto de 8k tokens: el default de Ollama (2k-4k según versión) se queda corto con el system prompt, los
# schemas de las tools y el historial, y Ollama trunca en silencio lo que no entra.
OLLAMA_NUM_CTX = 8192
# Temperatura 0: respuestas reproducibles y elección de tools más estable (lo que medimos en las evals).
OLLAMA_TEMPERATURE = 0.0
# Cargar qwen2.5:7b en frío tarda ~78 s en una GTX 1650 (más en CPU): la precarga tiene su propio timeout, más largo
# que el de cada pregunta (D-32).
# La precarga corre en un hilo aparte: en CPU cargar qwen en frío pasó los 300 s, y si se corta Ollama cancela la carga.
WARM_UP_TIMEOUT_SECONDS = 1800.0


class OllamaClient:
    """Cliente de chat con tool calling y structured output contra la API de Ollama."""

    def __init__(
        self,
        model: str,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
        max_output_tokens: int = 400,
        keep_alive: str | None = None,
    ) -> None:
        if not model.strip():
            raise ValueError("LLM_MODEL está vacío. Configuralo en .env (por ejemplo qwen2.5:7b).")
        if not base_url.strip():
            raise ValueError("OLLAMA_BASE_URL está vacía. Configurala en .env (por ejemplo http://localhost:11434).")
        if timeout_seconds <= 0:
            raise ValueError(f"El timeout tiene que ser positivo (se recibió {timeout_seconds}).")
        if max_output_tokens < 16:
            raise ValueError(f"max_output_tokens es demasiado chico ({max_output_tokens}).")
        self.max_output_tokens = max_output_tokens
        self.model = model
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds
        self.keep_alive = keep_alive
        self._transport = transport

    # Manda la conversación a Ollama y normaliza la respuesta.
    def chat(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """Llama a /api/chat; lanza LLMError (retryable o no) ante cualquier falla."""
        if not messages:
            raise ValueError("La conversación no puede estar vacía.")
        timeout = timeout_seconds or self.timeout_seconds
        started = time.perf_counter()
        # Un cliente por llamada: ollama.Client no acepta timeout por request y el costo de crearlo es despreciable.
        with self._translated_errors(timeout), ollama.Client(host=self.base_url, timeout=timeout, **self._client_kwargs()) as client:
            response = client.chat(
                model=self.model,
                messages=[_to_ollama_message(message) for message in messages],
                tools=tools or None,
                format=response_schema,
                # num_predict: tope de tokens de salida. En CPU se generan ~3 tokens/s: es lo que más pesa (D-22).
                options={"num_ctx": OLLAMA_NUM_CTX, "temperature": OLLAMA_TEMPERATURE, "num_predict": max_output_tokens or self.max_output_tokens},
                keep_alive=self.keep_alive,
            )
        latency_ms = round((time.perf_counter() - started) * 1000, 1)

        message = response.message
        tool_calls = [
            ToolCall(id=f"call_{index}", name=call.function.name, arguments=dict(call.function.arguments))
            for index, call in enumerate(message.tool_calls or [], start=1)
        ]
        return LLMResponse(
            content=message.content or "",
            tool_calls=tool_calls,
            model=response.model or self.model,
            input_tokens=response.prompt_eval_count or 0,
            output_tokens=response.eval_count or 0,
            latency_ms=latency_ms,
        )

    # Carga el modelo en memoria sin generar nada (D-32); devuelve los segundos que tardó.
    def warm_up(self, timeout_seconds: float = WARM_UP_TIMEOUT_SECONDS) -> float:
        """Mismo num_ctx que chat(): si cambia, Ollama recarga el modelo y la precarga no sirve."""
        started = time.perf_counter()
        with self._translated_errors(timeout_seconds), ollama.Client(host=self.base_url, timeout=timeout_seconds, **self._client_kwargs()) as client:
            client.generate(model=self.model, options={"num_ctx": OLLAMA_NUM_CTX}, keep_alive=self.keep_alive)
        return round(time.perf_counter() - started, 1)

    # Traduce las fallas de red y de Ollama a LLMError con mensajes accionables.
    @contextmanager
    def _translated_errors(self, timeout: float) -> Iterator[None]:
        try:
            yield
        except ollama.ResponseError as error:
            raise self._response_error(error) from error
        except ConnectionError as error:
            raise LLMError(f"No se pudo conectar con Ollama en {self.base_url}. ¿Está levantado el servicio? (docker compose up ollama)") from error
        except httpx.TimeoutException as error:
            raise LLMError(f"Ollama no respondió en {timeout:.0f} s con el modelo '{self.model}'. Si corre en CPU, probá subir LLM_TIMEOUT_SECONDS.") from error
        except httpx.HTTPError as error:
            raise LLMError(f"Error de red al hablar con Ollama en {self.base_url}: {error}") from error

    def _client_kwargs(self) -> dict[str, Any]:
        return {"transport": self._transport} if self._transport is not None else {}

    # Traduce un error HTTP de Ollama a un LLMError con un mensaje accionable.
    def _response_error(self, error: ollama.ResponseError) -> LLMError:
        """Decide si el error es transitorio (5xx) o no (modelo inexistente, pedido inválido)."""
        detail = str(error.error)
        if error.status_code == 404 and "not found" in detail.lower():
            return LLMError(f"No se encontró el modelo '{self.model}' en Ollama. Instalalo con: ollama pull {self.model}", retryable=False)
        if error.status_code >= 500:
            return LLMError(f"Ollama devolvió un error interno ({error.status_code}): {detail}")
        return LLMError(f"Ollama rechazó el pedido ({error.status_code}): {detail}", retryable=False)


# Precarga el modelo de chat al arrancar el backend (en un hilo aparte): la primera pregunta ya no paga la carga.
def warm_up_llm(settings: "Settings", transport: httpx.BaseTransport | None = None) -> bool:
    """Devuelve True si el modelo quedó cargado. Nunca lanza: si Ollama no está, la app arranca igual."""
    if settings.llm_provider != "ollama":
        return False
    client = OllamaClient(
        model=settings.llm_model,
        base_url=settings.ollama_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        transport=transport,
        keep_alive=settings.llm_keep_alive,
    )
    try:
        seconds = client.warm_up()
    except LLMError as error:
        logger.warning("No se pudo precargar el modelo %s: %s", settings.llm_model, error)
        return False
    logger.info("Modelo %s precargado en %.1f s (queda cargado %s)", settings.llm_model, seconds, settings.llm_keep_alive)
    return True


# Convierte un LLMMessage al formato de mensajes de Ollama.
def _to_ollama_message(message: LLMMessage) -> dict[str, Any]:
    """Ollama identifica la respuesta de una tool por nombre (tool_name), no por id."""
    payload: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.role == "assistant" and message.tool_calls:
        payload["tool_calls"] = [{"function": {"name": call.name, "arguments": _safe_arguments(call)}} for call in message.tool_calls]
    if message.role == "tool" and message.name:
        payload["tool_name"] = message.name
    return payload


# Argumentos de una tool call del historial como dict; si eran JSON inválido, se mandan vacíos.
def _safe_arguments(call: ToolCall) -> dict[str, Any]:
    """Evita que un argumento roto del historial rompa la llamada (el registro ya le devolvió el error al modelo)."""
    try:
        return call.parsed_arguments()
    except ValueError:
        return {}
