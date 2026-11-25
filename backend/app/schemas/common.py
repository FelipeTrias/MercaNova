"""Tipos y modelos compartidos por todos los schemas de la API."""

from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

# session_id: UUID generado por el frontend y guardado en localStorage.
SessionId = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")]
# product_id con el formato del dataset: MN-XXX-0001.
ProductId = Annotated[str, Field(min_length=1, max_length=16, pattern=r"^MN-[A-Z]{3}-\d{4}$")]
# Montos en USD expuestos por la API (internamente se manejan en centavos, D-16).
Money = Annotated[float, Field(ge=0)]


class StrictModel(BaseModel):
    """Base de todos los schemas: rechaza campos desconocidos y recorta espacios."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ErrorResponse(StrictModel):
    """Cuerpo de toda respuesta de error de la API."""

    detail: str = Field(description="Mensaje en español para mostrar al usuario.")
    code: str = Field(description="Código estable para el frontend: NOT_FOUND, CONFLICT, VALIDATION_ERROR…")
    data: dict[str, Any] | None = None


class Page(StrictModel, Generic[T]):
    """Respuesta paginada."""

    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
