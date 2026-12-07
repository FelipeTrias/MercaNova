"""Tests del contexto mínimo: compactación de resultados de tools y resumen de estado."""

import json

from app.assistant.context import MAX_RESULT_CHARS, MAX_STRING_CHARS, build_state_summary, compact_tool_result

PRODUCT = {
    "product_id": "MN-HEA-0003",
    "name": "Aether Calm ANC",
    "brand": "Aether",
    "current_price": 179.9,
    "description": "Texto larguísimo " * 100,
    "tags": ["a", "b"],
    "specs": [{"group": "Audio", "name": "Driver", "value": "40 mm", "unit": None}],
}


def test_filtra_por_los_campos_que_declara_la_tool_en_todos_los_niveles() -> None:
    fields = frozenset({"products", "product_id", "name", "current_price", "specs", "value"})

    result = compact_tool_result({"products": [PRODUCT], "debug": "x"}, fields)

    assert result == {"products": [{"product_id": "MN-HEA-0003", "name": "Aether Calm ANC", "current_price": 179.9, "specs": [{"name": "Driver", "value": "40 mm"}]}]}


def test_red_de_seguridad_corta_listas_a_5_y_avisa_el_total() -> None:
    products = [{**PRODUCT, "product_id": f"MN-HEA-{i:04d}"} for i in range(12)]

    result = compact_tool_result({"products": products}, frozenset({"products", "product_id"}))

    assert len(result["products"]) == 5
    assert result["products_total"] == 12


def test_recorta_textos_largos_aunque_la_tool_no_declare_campos() -> None:
    result = compact_tool_result({"product": PRODUCT}, None)

    assert len(result["product"]["description"]) == MAX_STRING_CHARS + 1
    assert result["product"]["description"].endswith("…")


def test_ficha_individual_conserva_multipoint_si_cabe_en_el_contexto() -> None:
    specs = [*PRODUCT["specs"] * 5, {"group": "Connectivity", "name": "Multipoint", "value": "No"}]
    detail = {**PRODUCT, "specs": specs}
    fields = frozenset({"product_id", "name", "specs", "value"})

    result = compact_tool_result(detail, fields, keep_specs=True)

    assert result["specs"][-1] == {"name": "Multipoint", "value": "No"}
    assert "specs_total" not in result


def test_respeta_el_tope_total_de_caracteres() -> None:
    huge = {"products": [{"product_id": f"MN-HEA-{i:04d}", "text": "x" * 290, "more": "y" * 290} for i in range(5)] * 3}

    result = compact_tool_result(huge, None)

    assert len(json.dumps(result, ensure_ascii=False)) <= MAX_RESULT_CHARS + 30


def test_resumen_de_estado_numera_los_productos_mostrados() -> None:
    message = build_state_summary([("MN-HEA-0003", "Aether Calm ANC"), ("MN-HEA-0011", "NovaTech Voice Pro")])

    assert message is not None and message.role == "system"
    assert "1) MN-HEA-0003 — Aether Calm ANC" in message.content
    assert "2) MN-HEA-0011 — NovaTech Voice Pro" in message.content
    assert build_state_summary([]) is None
