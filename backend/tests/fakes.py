"""Dobles de prueba compartidos. FakeLLM reemplaza a Ollama/OpenAI en todos los unit tests."""

from typing import Any

from app.assistant.llm_client import LLMError, LLMMessage, LLMResponse, ToolCall


class FakeLLM:
    """LLM guionado: devuelve las respuestas (o lanza los errores) en el orden dado y registra cada llamada.

    Ejemplo:
        llm = FakeLLM([
            FakeLLM.tool_call("search_products", {"query": "headphones"}),
            FakeLLM.final('{"message": "Te recomiendo...", "recommended_product_ids": ["MN-HEA-0001"]}'),
        ])
    """

    def __init__(self, script: list[LLMResponse | LLMError], model: str = "fake-llm") -> None:
        self.model = model
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "messages": list(messages),
                "tools": tools,
                "response_schema": response_schema,
                "timeout_seconds": timeout_seconds,
                "max_output_tokens": max_output_tokens,
            }
        )
        if not self._script:
            raise AssertionError("FakeLLM se quedó sin respuestas guionadas: el agente llamó al modelo más veces de lo esperado.")
        step = self._script.pop(0)
        if isinstance(step, LLMError):
            raise step
        return step

    @property
    def remaining(self) -> int:
        """Respuestas guionadas sin usar (útil para verificar que el agente no cortó antes)."""
        return len(self._script)

    @staticmethod
    def tool_call(name: str, arguments: dict[str, Any] | str, call_id: str = "call-1", tokens: int = 10) -> LLMResponse:
        """Respuesta donde el modelo pide una tool."""
        return LLMResponse(tool_calls=[ToolCall(id=call_id, name=name, arguments=arguments)], model="fake-llm", input_tokens=tokens, output_tokens=tokens)

    @staticmethod
    def final(content: str, tokens: int = 10) -> LLMResponse:
        """Respuesta final de texto (por ejemplo, el JSON del structured output)."""
        return LLMResponse(content=content, model="fake-llm", input_tokens=tokens, output_tokens=tokens)
