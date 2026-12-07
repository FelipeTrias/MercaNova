"""Implementación de LLMClient sobre la API de OpenAI (alternativa: no depender de un solo proveedor, D-20)."""

import json
import time
from typing import Any

import httpx2
import openai

from app.assistant.llm_client import LLMError, LLMMessage, LLMResponse, ToolCall

OPENAI_TEMPERATURE = 0.0


class OpenAIClient:
    """Cliente de chat con tool calling y structured output contra Chat Completions de OpenAI."""

    def __init__(
        self,
        model: str,
        api_key: str,
        timeout_seconds: float,
        base_url: str | None = None,
        http_client: httpx2.Client | None = None,
        max_output_tokens: int = 400,
    ) -> None:
        if not api_key.strip():
            raise LLMError("Falta OPENAI_API_KEY en .env para usar LLM_PROVIDER=openai. Cargala o volvé a LLM_PROVIDER=ollama.", retryable=False)
        if not model.strip():
            raise ValueError("OPENAI_MODEL está vacío. Configuralo en .env.")
        if timeout_seconds <= 0:
            raise ValueError(f"El timeout tiene que ser positivo (se recibió {timeout_seconds}).")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_output_tokens = max_output_tokens
        # max_retries=0: el retry lo hace RetryingLLMClient, igual para los dos proveedores.
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_seconds, max_retries=0, http_client=http_client)

    # Manda la conversación a OpenAI y normaliza la respuesta.
    def chat(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """Llama a chat.completions; lanza LLMError (retryable o no) ante cualquier falla."""
        if not messages:
            raise ValueError("La conversación no puede estar vacía.")
        request: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_openai_message(message) for message in messages],
            "temperature": OPENAI_TEMPERATURE,
            "max_completion_tokens": max_output_tokens or self.max_output_tokens,
            "timeout": timeout_seconds or self.timeout_seconds,
        }
        if tools:
            request["tools"] = tools
        if response_schema is not None:
            request["response_format"] = {"type": "json_schema", "json_schema": {"name": "assistant_reply", "schema": response_schema}}
        started = time.perf_counter()
        try:
            completion = self._client.chat.completions.create(**request)
        except openai.APITimeoutError as error:
            raise LLMError(f"OpenAI no respondió en {request['timeout']:.0f} s.") from error
        except openai.APIConnectionError as error:
            raise LLMError("No se pudo conectar con la API de OpenAI. Revisá la conexión a internet.") from error
        except openai.AuthenticationError as error:
            raise LLMError("OPENAI_API_KEY inválida o vencida. Revisala en .env.", retryable=False) from error
        except openai.NotFoundError as error:
            raise LLMError(f"OpenAI no encontró el modelo '{self.model}'. Revisá OPENAI_MODEL en .env.", retryable=False) from error
        except openai.RateLimitError as error:
            raise LLMError("OpenAI rechazó el pedido por límite de uso (429). Esperá unos segundos.") from error
        except openai.APIStatusError as error:
            retryable = error.status_code >= 500
            raise LLMError(f"OpenAI devolvió un error {error.status_code}.", retryable=retryable) from error
        latency_ms = round((time.perf_counter() - started) * 1000, 1)

        if not completion.choices:
            raise LLMError("OpenAI devolvió una respuesta sin contenido.")
        message = completion.choices[0].message
        tool_calls = [
            ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
            for call in (message.tool_calls or [])
            if getattr(call, "function", None) is not None
        ]
        usage = completion.usage
        return LLMResponse(
            content=message.content or "",
            tool_calls=tool_calls,
            model=completion.model or self.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
        )


# Convierte un LLMMessage al formato de Chat Completions.
def _to_openai_message(message: LLMMessage) -> dict[str, Any]:
    """OpenAI identifica la respuesta de una tool por tool_call_id y espera los argumentos como string JSON."""
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id or "", "content": message.content}
    payload: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.role == "assistant" and message.tool_calls:
        payload["content"] = message.content or None
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments if isinstance(call.arguments, str) else json.dumps(call.arguments)},
            }
            for call in message.tool_calls
        ]
    return payload
