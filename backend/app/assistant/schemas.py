"""Structured output del asistente: lo que el modelo devuelve en la llamada final (contrato de la base común).

El modelo solo elige IDs y redacta el mensaje. La comparación y las tarjetas las arma el backend con datos de la
base a partir de esos IDs, y el guardrail de salida valida que existan (RF-07 / RF-18).
"""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import ProductId


class AssistantReply(BaseModel):
    """Respuesta final estructurada de un turno."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000, description="Texto para el usuario, en su idioma.")
    recommended_product_ids: list[ProductId] = Field(default_factory=list, max_length=5)
    compare_product_ids: list[ProductId] = Field(
        default_factory=list, max_length=4, description="Vacío o entre 2 y 4 IDs si el usuario pidió comparar."
    )
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _check_consistency(self) -> "AssistantReply":
        if len(self.compare_product_ids) == 1:
            raise ValueError("compare_product_ids debe estar vacío o tener entre 2 y 4 productos.")
        if self.needs_clarification and not self.clarification_question:
            raise ValueError("Si needs_clarification es true, clarification_question es obligatoria.")
        return self
