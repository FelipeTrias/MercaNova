"""Interfaz para llamar al modelo (contrato de la base común).

El loop del agente solo conoce `LLMClient`. Las implementaciones (Ollama por defecto, OpenAI como alternativa)
las agrega el recorrido Asistir en este mismo módulo; los tests usan `FakeLLM` (backend/tests/fakes.py).
Las llamadas son sincrónicas: FastAPI corre los endpoints sync en un threadpool y el código queda más simple.
"""

import json
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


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
    ) -> LLMResponse:
        """Manda la conversación al modelo.

        - `tools`: schemas en formato function-calling (los genera ToolRegistry.schemas_for).
        - `response_schema`: JSON schema para pedir structured output (se usa en la llamada final, sin tools).
        - Lanza LLMError ante cualquier falla del proveedor; nunca otra excepción.
        """
        ...
