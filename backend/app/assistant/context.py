"""Contexto mínimo para el modelo (D-22): resultados de tools compactados, historial recortado y resumen de estado.

En CPU el costo de cada llamada al LLM crece con los tokens de entrada (el modelo tiene que leer todo el contexto en
cada paso). Por eso:
- cada tool declara en `ToolSpec.model_fields` qué campos le sirven al modelo;
- el loop aplica además una red de seguridad igual para todas: listas cortadas a MAX_LIST_ITEMS, textos largos
  recortados y un tope de caracteres por resultado;
- el historial lleva solo los textos de los últimos N turnos, más un resumen corto de los productos mostrados.
"""

import json
from typing import Any

from app.assistant.llm_client import LLMMessage

MAX_LIST_ITEMS = 5
MAX_STRING_CHARS = 300
MAX_RESULT_CHARS = 3000


# Compacta el resultado de una tool antes de pasárselo al modelo.
def compact_tool_result(
    data: dict[str, Any], model_fields: frozenset[str] | None, *, keep_specs: bool = False,
) -> dict[str, Any]:
    """Filtra por los campos declarados por la tool y aplica la red de seguridad (listas, textos, tope total)."""
    specs = data.get("specs")
    if keep_specs and isinstance(specs, list) and len(specs) > MAX_LIST_ITEMS:
        detail = _project(data, model_fields, MAX_LIST_ITEMS)
        if "specs" in detail:
            detail["specs"] = [_project(spec, model_fields, MAX_LIST_ITEMS) for spec in specs]
            detail.pop("specs_total", None)
            if len(json.dumps(detail, ensure_ascii=False)) <= MAX_RESULT_CHARS:
                return detail
    for max_items in (MAX_LIST_ITEMS, 3, 1):
        compacted = _project(data, model_fields, max_items)
        if len(json.dumps(compacted, ensure_ascii=False)) <= MAX_RESULT_CHARS:
            return compacted
    text = json.dumps(compacted, ensure_ascii=False)
    return {"resultado_recortado": text[:MAX_RESULT_CHARS] + "…"}


def _project(value: Any, fields: frozenset[str] | None, max_items: int) -> Any:
    if isinstance(value, dict):
        projected: dict[str, Any] = {}
        for key, item in value.items():
            if fields is not None and key not in fields:
                continue
            projected[key] = _project(item, fields, max_items)
            if isinstance(item, list) and len(item) > max_items:
                projected[f"{key}_total"] = len(item)  # el modelo sabe que hay más de los que ve
        return projected
    if isinstance(value, list):
        return [_project(item, fields, max_items) for item in value[:max_items]]
    if isinstance(value, str) and len(value) > MAX_STRING_CHARS:
        return value[:MAX_STRING_CHARS] + "…"
    return value


# Arma el mensaje de sistema con los productos mostrados en el turno anterior.
def build_state_summary(shown_products: list[tuple[str, str]]) -> LLMMessage | None:
    """Permite resolver "el segundo" o "ese" sin pasar el historial completo de tools."""
    if not shown_products:
        return None
    lines = [f"{index}) {product_id} — {name}" for index, (product_id, name) in enumerate(shown_products, start=1)]
    content = "Estado de la conversación. Productos que le mostraste al usuario en el turno anterior, en orden:\n" + "\n".join(lines)
    return LLMMessage(role="system", content=content)
