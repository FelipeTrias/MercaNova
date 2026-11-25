"""Conversión de errores a respuestas HTTP con el formato común {detail, code, data}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.errors import DomainError
from app.schemas.common import ErrorResponse

logger = logging.getLogger("mercanova.api")


# Arma la respuesta JSON de error con el schema compartido.
def _error_response(status_code: int, detail: str, code: str, data: dict | None = None) -> JSONResponse:
    """Devuelve un JSONResponse con ErrorResponse."""
    body = ErrorResponse(detail=detail, code=code, data=data)
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


# Registra los handlers de errores en la app.
def register_error_handlers(app: FastAPI) -> None:
    """Conecta DomainError, errores de validación y errores inesperados con el formato común."""

    @app.exception_handler(DomainError)
    async def handle_domain_error(_request: Request, error: DomainError) -> JSONResponse:
        return _error_response(error.status_code, error.message, error.code, error.data)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(part) for part in item["loc"] if part != "body"), "message": item["msg"]}
            for item in error.errors()
        ]
        names = ", ".join(field["field"] for field in fields if field["field"]) or "request"
        return _error_response(422, f"Datos inválidos en: {names}.", "VALIDATION_ERROR", {"errors": fields})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, error: Exception) -> JSONResponse:
        logger.exception("Error inesperado", exc_info=error)
        return _error_response(500, "Ocurrió un error inesperado. Probá de nuevo en unos segundos.", "INTERNAL_ERROR")
