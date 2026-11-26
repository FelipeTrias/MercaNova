"""Tests de los logs JSON (saneo de datos sensibles) y del detector de idioma."""

import json
import logging

import pytest

from app.assistant.language import detect_language, language_mismatch
from app.observability.logging import JsonFormatter, log_event, new_run_id, sanitize


def _format(event: str, **fields: object) -> dict:
    logger = logging.getLogger("test.json")
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = Capture()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        log_event(logger, event, **fields)
    finally:
        logger.removeHandler(handler)
    return json.loads(JsonFormatter().format(records[0]))


def test_cada_log_es_json_con_evento_y_run_id() -> None:
    line = _format("tool_call", run_id="run_abc", tool="search_products", duration_ms=12.5)

    assert line["event"] == "tool_call"
    assert line["run_id"] == "run_abc"
    assert line["tool"] == "search_products"
    assert {"ts", "level", "logger"} <= set(line)


def test_no_loguea_datos_personales_ni_secretos() -> None:
    line = _format(
        "tool_call",
        run_id="run_abc",
        customer_email="ana@example.com",
        args={"query": "auriculares para ana@example.com", "address": "Av. Italia 1234"},
        note="clave sk-proj-1234567890abcdef",
    )

    text = json.dumps(line)
    assert "ana@example.com" not in text
    assert "Av. Italia" not in text
    assert "sk-proj" not in text
    assert line["args"]["query"] == "auriculares para [email]"


def test_recorta_valores_largos() -> None:
    assert len(sanitize({"result": "x" * 2000})["result"]) == 501


def test_run_id_es_unico() -> None:
    assert new_run_id() != new_run_id()
    assert new_run_id().startswith("run_")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Te recomiendo los auriculares Aether porque son cómodos para videollamadas.", "es"),
        ("I recommend the Aether headphones because they are comfortable for calls.", "en"),
        ("Based on your requirements, here are some options within your budget.", "en"),
        ("¿Cuánto sale el MN-HEA-0003?", "es"),
        ("MN-HEA-0003", "unknown"),
    ],
)
def test_detect_language(text: str, expected: str) -> None:
    assert detect_language(text) == expected


def test_language_mismatch_solo_si_ambos_son_claros() -> None:
    assert language_mismatch("Necesito auriculares para trabajar, ¿qué me recomendás?", "I recommend the Aether headphones for you.")
    assert not language_mismatch("Necesito auriculares para trabajar", "Te recomiendo los Aether para trabajar.")
    assert not language_mismatch("ok", "I recommend the Aether headphones for you.")
    assert not language_mismatch("I need headphones for work, any recommendation?", "I recommend the Aether headphones for you.")
