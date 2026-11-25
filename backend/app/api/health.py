"""Endpoint de salud: lo usan Docker (healthcheck) y el frontend."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.config import APP_NAME, APP_VERSION, Settings, get_settings

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Respuesta de /api/health."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    app: str
    version: str
    llm_provider: str


# Responde que el backend está vivo y qué proveedor de LLM tiene configurado.
@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Indica que la API está levantada."""
    return HealthResponse(status="ok", app=APP_NAME, version=APP_VERSION, llm_provider=settings.llm_provider)
