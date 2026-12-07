"""Interfaz para llamar al modelo (contrato de la base común), retry y factory.

El loop del agente solo conoce `LLMClient`. Implementaciones: `llm_ollama.OllamaClient` (default) y
`llm_openai.OpenAIClient` (alternativa, D-03). `RetryingLLMClient` envuelve a cualquiera de las dos y reintenta solo
los errores transitorios; `create_llm_client(settings)` arma la combinación según `.env`. Los tests usan `FakeLLM`.
Las llamadas son sincrónicas: FastAPI corre los endpoints sync en un threadpool y el código queda más simple.
"""

import json
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger("mercanova.llm")


class LLMError(Exception):
    """Falla al llamar al modelo. `retryable` indica si tiene sentido reintentar (timeout, conexión, 5xx)."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class ToolCall(BaseModel):
    """Pedido del modelo de ejecutar una tool."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments: dict[str, Any] | str = Field(description="Ollama los manda como dict, OpenAI como string JSON.")

    # Devuelve los argumentos como dict, parseando el JSON si vinieron como string.
    def parsed_arguments(self) -> dict[str, Any]:
        """Normaliza los argumentos; lanza ValueError si no son un objeto JSON válido."""
        if isinstance(self.arguments, dict):
            return self.arguments
        try:
            parsed = json.loads(self.arguments) if self.arguments.strip() else {}
        except json.JSONDecodeError as error:
            raise ValueError(f"Los argumentos de '{self.name}' no son JSON válido.") from error
        if not isinstance(parsed, dict):
            raise ValueError(f"Los argumentos de '{self.name}' tienen que ser un objeto JSON.")
        return parsed


class LLMMessage(BaseModel):
    """Mensaje de la conversación que se le pasa al modelo."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list, description="Solo en mensajes del assistant.")
    tool_call_id: str | None = Field(default=None, description="Solo en mensajes de tool: a qué llamada responde.")
    name: str | None = Field(default=None, description="Solo en mensajes de tool: nombre de la tool.")


class LLMResponse(BaseModel):
    """Respuesta normalizada del modelo, igual para cualquier proveedor."""

    model_config = ConfigDict(extra="forbid")

    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    model: str
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0, ge=0, description="Duración de la llamada al proveedor, en milisegundos.")

    @property
    def total_tokens(self) -> int:
        """Tokens de entrada + salida (para el tope de tokens por turno)."""
        return self.input_tokens + self.output_tokens


@runtime_checkable
class LLMClient(Protocol):
    """Lo único que el agente necesita de un proveedor de LLM."""

    model: str

    def chat(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """Manda la conversación al modelo.

        - `tools`: schemas en formato function-calling (los genera ToolRegistry.schemas_for).
        - `response_schema`: JSON schema para pedir structured output (se usa en la llamada final, sin tools).
        - `max_output_tokens`: tope de tokens de salida de esta llamada; None usa el del cliente.
        - Lanza LLMError ante cualquier falla del proveedor; nunca otra excepción.
        """
        ...


class RetryingLLMClient:
    """Envoltorio que reintenta con backoff exponencial los LLMError transitorios (retryable=True).

    `max_attempts` es el total de intentos por llamada (el límite de retry visto en clase: 3). Los errores no
    transitorios (modelo inexistente, API key inválida, pedido inválido) se propagan enseguida, sin reintentar.
    Si se pasa `timeout_seconds`, es el **presupuesto total** de la llamada (intentos + esperas): cada intento recibe el
    tiempo que queda y no se reintenta si ya no alcanza. Así el agente garantiza el timeout del turno (D-21).
    """

    # Debajo de este tiempo restante no tiene sentido otro intento: devolvería timeout seguro.
    MIN_ATTEMPT_SECONDS = 2.0

    def __init__(
        self,
        inner: LLMClient,
        *,
        max_attempts: int = 3,
        base_delay_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_attempts < 1:
            raise ValueError(f"max_attempts tiene que ser al menos 1 (se recibió {max_attempts}).")
        if base_delay_seconds < 0:
            raise ValueError("base_delay_seconds no puede ser negativo.")
        self.inner = inner
        self.max_attempts = max_attempts
        self.base_delay_seconds = base_delay_seconds
        self._sleep = sleep
        self._clock = clock

    @property
    def model(self) -> str:
        """Modelo del cliente envuelto."""
        return self.inner.model

    # Llama al cliente envuelto y reintenta solo ante errores transitorios.
    def chat(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """Devuelve la respuesta del modelo o el último LLMError si se agotaron los intentos o el presupuesto."""
        deadline = self._clock() + timeout_seconds if timeout_seconds is not None else None
        for attempt in range(1, self.max_attempts + 1):
            remaining = deadline - self._clock() if deadline is not None else None
            try:
                return self.inner.chat(
                    messages, tools=tools, response_schema=response_schema, timeout_seconds=remaining, max_output_tokens=max_output_tokens
                )
            except LLMError as error:
                if not error.retryable or attempt == self.max_attempts:
                    raise
                delay = self.base_delay_seconds * (2 ** (attempt - 1))
                if deadline is not None and deadline - self._clock() - delay < self.MIN_ATTEMPT_SECONDS:
                    raise  # no queda tiempo para otro intento útil

                logger.warning(
                    "Falla transitoria del LLM (intento %d de %d), reintento en %.1fs: %s",
                    attempt,
                    self.max_attempts,
                    delay,
                    error,
                )
                self._sleep(delay)
        raise AssertionError("inalcanzable: el loop siempre devuelve o lanza")  # pragma: no cover


# Arma el cliente de LLM configurado en .env (proveedor + retry).
def create_llm_client(settings: "Settings") -> LLMClient:
    """Devuelve un RetryingLLMClient sobre Ollama u OpenAI según LLM_PROVIDER."""
    inner: LLMClient
    if settings.llm_provider == "ollama":
        from app.assistant.llm_ollama import OllamaClient

        inner = OllamaClient(
            model=settings.llm_model,
            base_url=settings.ollama_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            max_output_tokens=settings.llm_max_output_tokens,
            keep_alive=settings.llm_keep_alive,  # sin esto Ollama descarga el modelo a los 5 min sin uso (D-32)
        )
    else:
        from app.assistant.llm_openai import OpenAIClient

        inner = OpenAIClient(
            model=settings.openai_model,
            api_key=settings.openai_api_key,
            timeout_seconds=settings.llm_timeout_seconds,
            max_output_tokens=settings.llm_max_output_tokens,
        )
    return RetryingLLMClient(inner, max_attempts=settings.llm_max_attempts)
