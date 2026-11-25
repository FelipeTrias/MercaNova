"""Tests del endpoint de salud y de la configuración."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app


def test_health_devuelve_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "MercaNova"
    assert body["llm_provider"] in {"ollama", "openai"}


def test_settings_rechaza_proveedor_desconocido() -> None:
    with pytest.raises(ValidationError):
        Settings(llm_provider="gemini")  # type: ignore[arg-type]


def test_settings_rechaza_max_agent_steps_fuera_de_rango() -> None:
    with pytest.raises(ValidationError):
        Settings(max_agent_steps=0)
