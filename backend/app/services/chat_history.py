"""Historial del chat por sesión (recorrido Asistir): guardar mensajes y leer el contexto mínimo para el modelo."""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChatMessage, Product


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# Guarda el mensaje del usuario.
def save_user_message(db: Session, session_id: str, content: str) -> ChatMessage:
    """Persiste un mensaje del usuario y lo devuelve."""
    if not session_id.strip():
        raise ValueError("session_id no puede estar vacío.")
    message = ChatMessage(session_id=session_id, role="user", content=content, created_at=_now())
    db.add(message)
    db.commit()
    return message


# Guarda la respuesta del asistente con su payload estructurado y el run_id del turno.
def save_assistant_message(db: Session, session_id: str, content: str, run_id: str, payload: dict[str, Any]) -> ChatMessage:
    """Persiste la respuesta del asistente (texto + IDs recomendados, etc.)."""
    if not session_id.strip():
        raise ValueError("session_id no puede estar vacío.")
    message = ChatMessage(
        session_id=session_id,
        role="assistant",
        content=content,
        run_id=run_id,
        payload_json=json.dumps(payload, ensure_ascii=False),
        created_at=_now(),
    )
    db.add(message)
    db.commit()
    return message


# Últimos N turnos (pares usuario/asistente) en orden cronológico.
def recent_messages(db: Session, session_id: str, turns: int) -> list[ChatMessage]:
    """Devuelve como máximo 2*turns mensajes, del más viejo al más nuevo."""
    if turns < 0:
        raise ValueError(f"turns no puede ser negativo (se recibió {turns}).")
    if turns == 0:
        return []
    rows = db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.id.desc()).limit(turns * 2)
    ).all()
    return list(reversed(rows))


# Productos que el asistente mostró en su última respuesta, con su nombre, para resolver "el segundo".
def last_shown_products(db: Session, session_id: str) -> list[tuple[str, str]]:
    """Devuelve [(product_id, name)] de la última respuesta del asistente (recomendados y comparados)."""
    last = db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == session_id, ChatMessage.role == "assistant").order_by(ChatMessage.id.desc()).limit(1)
    ).first()
    if last is None or not last.payload_json:
        return []
    payload = json.loads(last.payload_json)
    ids: list[str] = []
    for product_id in [*payload.get("recommended_product_ids", []), *payload.get("compare_product_ids", [])]:
        if product_id not in ids:
            ids.append(product_id)
    if not ids:
        return []
    names = dict(db.execute(select(Product.product_id, Product.name).where(Product.product_id.in_(ids))).all())
    return [(product_id, names[product_id]) for product_id in ids if product_id in names]
