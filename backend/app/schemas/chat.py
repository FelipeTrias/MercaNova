"""Schemas del chat y la voz (recorrido Asistir). Contrato documentado en docs/API.md."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import ProductId, SessionId, StrictModel

MAX_CHAT_MESSAGE_CHARS = 1000


class ChatRequest(StrictModel):
    """POST /api/chat."""

    session_id: SessionId
    message: str = Field(min_length=1, max_length=MAX_CHAT_MESSAGE_CHARS)


class ComparisonRow(StrictModel):
    """Fila de la tabla comparativa: un atributo y su valor por producto (None si no aplica)."""

    attribute: str
    values: dict[str, str | None] = Field(description="product_id → valor listo para mostrar.")


class ComparisonOut(StrictModel):
    """Tabla comparativa armada por el backend con datos de la base (no por el texto del modelo)."""

    product_ids: list[ProductId] = Field(min_length=2, max_length=4)
    rows: list[ComparisonRow]


class ChatResponse(StrictModel):
    """Respuesta de un turno del asistente.

    El frontend arma las tarjetas a partir de `recommended_product_ids` pidiendo los datos a la API;
    nunca muestra precios o stock sacados de `message`.
    """

    run_id: str = Field(description="ID del turno; aparece en todos los logs de ese turno.")
    message: str
    recommended_product_ids: list[ProductId] = Field(default_factory=list, max_length=5)
    comparison: ComparisonOut | None = None
    needs_clarification: bool = False
    clarification_question: str | None = None
    cart_updated: bool = Field(default=False, description="True si en el turno se agregó algo al carrito.")
    fallback: bool = Field(default=False, description="True si el LLM falló y se devolvió la respuesta segura.")


class ChatMessageOut(StrictModel):
    """Mensaje del historial (GET /api/chat/history)."""

    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    recommended_product_ids: list[ProductId] = Field(default_factory=list)


class TranscriptionOut(StrictModel):
    """POST /api/voice/transcribe."""

    text: str = Field(min_length=1)
    language: str | None = None
    duration_seconds: float = Field(ge=0)
