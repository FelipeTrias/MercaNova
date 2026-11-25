"""Jerarquía común de errores de dominio (D-19).

Cada módulo define su excepción heredando de DomainError (CatalogError, CartError, CheckoutError…). El mismo error:
- en la API se convierte en una respuesta HTTP {detail, code, data} (ver app/api/errors.py);
- en una tool del asistente se devuelve al modelo como tool result {"error": ...} (ver app/assistant/tools/base.py).
"""

from typing import Any


class DomainError(Exception):
    """Error de negocio esperado, con mensaje en español para el usuario."""

    status_code: int = 400
    code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None, data: dict[str, Any] | None = None) -> None:
        if not message.strip():
            raise ValueError("Un DomainError necesita un mensaje.")
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.data = data


class NotFoundError(DomainError):
    """El recurso pedido no existe (404)."""

    status_code = 404
    code = "NOT_FOUND"


class ConflictError(DomainError):
    """La operación choca con el estado actual: sin stock, precio cambiado, producto inactivo (409)."""

    status_code = 409
    code = "CONFLICT"


class ServiceUnavailableError(DomainError):
    """Una dependencia externa (Ollama, Whisper) no está disponible (503)."""

    status_code = 503
    code = "SERVICE_UNAVAILABLE"
