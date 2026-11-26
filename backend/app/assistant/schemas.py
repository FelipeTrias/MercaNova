"""Structured output del asistente: lo que el modelo devuelve en la respuesta final (contrato de Asistir).

El modelo solo elige IDs y redacta el mensaje. La comparación y las tarjetas las arma el backend con datos de la
base a partir de esos IDs, y el guardrail de salida valida que existan (RF-07 / RF-18).

Las reglas de consistencia van en código (D-23), no solo en el prompt: `intent` es obligatorio y condiciona qué
campos tienen que venir. En la primera medición (D-20) los modelos recomendaban productos en el texto y dejaban
`recommended_product_ids` vacío; con este schema esa respuesta es inválida y el agente reintenta.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import ProductId

Intent = Literal["recommend", "compare", "clarify", "inform", "out_of_scope"]


class AssistantReply(BaseModel):
    """Respuesta final estructurada de un turno."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    intent: Intent = Field(
        description=(
            "recommend = recomendás productos; compare = comparás productos; clarify = necesitás una aclaración; "
            "inform = respondés un dato (precio, stock, carrito) sin recomendar; out_of_scope = no es sobre la tienda."
        )
    )
    message: str = Field(min_length=1, max_length=2000, description="Texto para el usuario, en su idioma.")
    recommended_product_ids: list[ProductId] = Field(
        default_factory=list, max_length=5, description="IDs de TODOS los productos que recomendás en message. Obligatorio si intent es recommend."
    )
    compare_product_ids: list[ProductId] = Field(
        default_factory=list, max_length=4, description="Entre 2 y 4 IDs si intent es compare; vacío si no."
    )
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _check_consistency(self) -> "AssistantReply":
        if len(self.compare_product_ids) == 1:
            raise ValueError("compare_product_ids debe estar vacío o tener entre 2 y 4 productos.")
        if self.needs_clarification and not self.clarification_question:
            raise ValueError("Si needs_clarification es true, clarification_question es obligatoria.")
        if self.intent == "recommend" and not self.recommended_product_ids:
            raise ValueError("intent es recommend: recommended_product_ids tiene que tener los IDs de los productos recomendados.")
        if self.intent == "compare" and len(self.compare_product_ids) < 2:
            raise ValueError("intent es compare: compare_product_ids tiene que tener entre 2 y 4 IDs.")
        if self.intent == "clarify" and not self.needs_clarification:
            raise ValueError("intent es clarify: needs_clarification tiene que ser true y clarification_question tener la pregunta.")
        return self
