"""Logs estructurados en JSON con un run_id por turno del chat (observabilidad, D-24).

Cada línea es un objeto JSON: {"ts", "level", "logger", "event", "run_id", ...campos}. Antes de escribir se
sanean los campos: se borran claves sensibles, se enmascaran emails y API keys y se recortan los valores largos.
"""

import json
import logging
import re
import sys
import uuid
from datetime import UTC, datetime
from typing import Any

# Claves que nunca se loguean (datos personales o secretos).
SENSITIVE_KEYS = frozenset({"email", "customer", "customer_name", "customer_email", "address", "shipping_address", "api_key", "authorization", "password"})
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
API_KEY_PATTERN = re.compile(r"\b(sk|aw)-[A-Za-z0-9_-]{8,}")
MAX_VALUE_CHARS = 500


class JsonFormatter(logging.Formatter):
    """Formatea cada registro como una línea JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", None) or record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(sanitize(fields))
        elif record.args or getattr(record, "event", None) is None:
            payload["message"] = sanitize_value(record.getMessage())
        if record.exc_info:
            payload["error"] = sanitize_value(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


# Configura el logging de toda la app en formato JSON (se llama al arrancar).
def configure_logging(level: str = "INFO") -> None:
    """Reemplaza los handlers del logger raíz por uno que escribe JSON en stdout."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)


# Genera el ID de un turno del chat.
def new_run_id() -> str:
    """Devuelve un ID corto y único para correlacionar los logs de un turno."""
    return f"run_{uuid.uuid4().hex[:12]}"


# Escribe un evento estructurado.
def log_event(logger: logging.Logger, event: str, *, level: int = logging.INFO, **fields: Any) -> None:
    """Loguea `event` con sus campos (saneados por el formatter)."""
    if not event.strip():
        raise ValueError("El evento del log no puede estar vacío.")
    logger.log(level, event, extra={"event": event, "fields": fields})


# Sanea un dict de campos antes de loguearlo.
def sanitize(fields: dict[str, Any]) -> dict[str, Any]:
    """Borra claves sensibles y sanea los valores recursivamente."""
    return {key: sanitize_value(value) for key, value in fields.items() if key.lower() not in SENSITIVE_KEYS}


def sanitize_value(value: Any) -> Any:
    """Enmascara emails y API keys y recorta textos largos."""
    if isinstance(value, dict):
        return sanitize(value)
    if isinstance(value, list | tuple):
        return [sanitize_value(item) for item in value]
    if isinstance(value, str):
        masked = API_KEY_PATTERN.sub("[api-key]", EMAIL_PATTERN.sub("[email]", value))
        return masked if len(masked) <= MAX_VALUE_CHARS else masked[:MAX_VALUE_CHARS] + "…"
    return value
