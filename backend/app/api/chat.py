"""Endpoints del chat (recorrido Asistir, PR D). El loop del agente vive en assistant/agent.py; acá solo se expone.

- POST /api/chat          → un turno completo (ChatResponse).
- POST /api/chat/stream   → el mismo turno como Server-Sent Events: `step` por cada paso ("Buscando productos…")
                            y un `final` con el ChatResponse (o `error`).
- GET  /api/chat/history  → mensajes de la sesión.
- GET  /api/chat/status   → proveedor, modelo y si corre acelerado (para avisar que puede tardar).
Las fallas del LLM no son errores HTTP: el agente devuelve el fallback seguro (`fallback: true`).
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import contextmanager
from functools import lru_cache
from typing import Annotated, Any

import ollama
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.assistant.agent import AgentConfig, AgentEvent, AgentResult, ShoppingAgent
from app.assistant.llm_client import create_llm_client
from app.assistant.tools import build_registry
from app.config import get_settings
from app.db.session import get_db
from app.errors import DomainError
from app.schemas.chat import ChatMessageOut, ChatRequest, ChatResponse
from app.schemas.common import ErrorResponse, SessionId
from app.services import chat_history
from app.services.comparison import build_comparison

router = APIRouter(tags=["asistir"])
logger = logging.getLogger("mercanova.api.chat")

DbSession = Annotated[Session, Depends(get_db)]
ERRORS = {422: {"model": ErrorResponse}}
MAX_HISTORY_MESSAGES = 100
STATUS_TIMEOUT_SECONDS = 2.0


class ChatStatusOut(BaseModel):
    """GET /api/chat/status."""

    provider: str
    model: str
    accelerated: bool | None


class EmptyMessageError(DomainError):
    status_code = 422
    code = "EMPTY_MESSAGE"


# Un solo agente por proceso: el cliente del LLM y el registro de tools no guardan estado de la sesión.
@lru_cache
def get_agent() -> ShoppingAgent:
    """Agente con el LLM de .env y las tools reales de cliente (los tests lo reemplazan con FakeLLM)."""
    settings = get_settings()
    return ShoppingAgent(create_llm_client(settings), build_registry(), AgentConfig.from_settings(settings))


Agent = Annotated[ShoppingAgent, Depends(get_agent)]


def _check_message(body: ChatRequest) -> str:
    text = body.message.strip()
    if not text:
        raise EmptyMessageError("Escribí una consulta para el asistente.")
    return text


# Convierte el resultado interno del agente en el contrato público (docs/API.md).
def to_response(db: Session, result: AgentResult) -> ChatResponse:
    """La tabla comparativa se arma acá con datos de la base, nunca con el texto del modelo."""
    comparison = build_comparison(db, result.compare_product_ids) if len(result.compare_product_ids) >= 2 else None
    return ChatResponse(
        run_id=result.run_id,
        message=result.message,
        recommended_product_ids=result.recommended_product_ids[:5],
        comparison=comparison,
        needs_clarification=result.needs_clarification,
        clarification_question=result.clarification_question,
        cart_updated=result.cart_updated,
        fallback=result.fallback,
    )


@router.post("/chat", response_model=ChatResponse, responses=ERRORS)
def chat(db: DbSession, agent: Agent, body: ChatRequest) -> ChatResponse:
    """Un turno del asistente, sin streaming."""
    text = _check_message(body)
    return to_response(db, agent.run_turn(db, body.session_id, text))


# Sesión propia para el hilo del stream: la del request (get_db) se cierra cuando la ruta devuelve la respuesta.
# Usa el mismo proveedor que get_db (incluido el override de los tests).
def _session_provider(request: Request) -> Callable[[], Any]:
    return request.app.dependency_overrides.get(get_db, get_db)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream", responses={200: {"content": {"text/event-stream": {}}}, **ERRORS})
async def chat_stream(request: Request, agent: Agent, body: ChatRequest) -> StreamingResponse:
    """Mismo turno que POST /api/chat, informando el progreso como Server-Sent Events."""
    text = _check_message(body)
    provider = _session_provider(request)
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    def push(chunk: str | None) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, chunk)

    def on_event(event: AgentEvent) -> None:
        if event.type != "final":  # el final lo manda run() con la respuesta completa
            push(_sse("step", {"type": event.type, "label": event.label, "tool": event.tool}))

    def run() -> None:
        try:
            with contextmanager(provider)() as db:
                result = agent.run_turn(db, body.session_id, text, on_event=on_event)
                push(_sse("final", to_response(db, result).model_dump(mode="json")))
        except Exception:  # noqa: BLE001  (el stream siempre termina con un evento, nunca cortado)
            logger.exception("Falló el turno del chat en streaming")
            push(_sse("error", {"detail": "No se pudo completar la respuesta. Probá de nuevo.", "code": "CHAT_FAILED"}))
        finally:
            push(None)

    async def events() -> AsyncIterator[str]:
        task = loop.run_in_executor(None, run)
        while (chunk := await queue.get()) is not None:
            yield chunk
        await task

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/chat/history", response_model=list[ChatMessageOut], responses=ERRORS)
def history(db: DbSession, session_id: Annotated[SessionId, Query()], limit: Annotated[int, Query(ge=1, le=MAX_HISTORY_MESSAGES)] = 50) -> list[ChatMessageOut]:
    """Mensajes de la sesión en orden cronológico (los últimos `limit`)."""
    messages = chat_history.recent_messages(db, session_id, turns=(limit + 1) // 2)[-limit:]
    return [
        ChatMessageOut(
            role=message.role,  # type: ignore[arg-type]
            content=message.content,
            created_at=message.created_at,
            recommended_product_ids=json.loads(message.payload_json).get("recommended_product_ids", []) if message.payload_json else [],
        )
        for message in messages
    ]


def _ollama_accelerated(base_url: str, model: str) -> bool | None:
    """True si el modelo cargado en Ollama está entero en GPU; None si no está cargado o Ollama no responde."""
    try:
        with ollama.Client(host=base_url, timeout=STATUS_TIMEOUT_SECONDS) as client:
            loaded = client.ps().models
    except Exception:  # noqa: BLE001  (es solo un aviso de la UI: si falla, se informa "no se sabe")
        return None
    for entry in loaded:
        if entry.model == model or (entry.model or "").split(":")[0] == model.split(":")[0]:
            return bool(entry.size and entry.size_vram and entry.size_vram >= entry.size)
    return None


@router.get("/chat/status", response_model=ChatStatusOut)
def chat_status() -> ChatStatusOut:
    """Qué modelo responde y si está acelerado por GPU (el chat avisa que puede tardar si no lo está)."""
    settings = get_settings()
    if settings.llm_provider == "openai":
        return ChatStatusOut(provider="openai", model=settings.openai_model, accelerated=True)
    return ChatStatusOut(provider="ollama", model=settings.llm_model, accelerated=_ollama_accelerated(settings.ollama_base_url, settings.llm_model))

