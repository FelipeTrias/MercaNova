"""Punto de entrada de la API de MercaNova (FastAPI)."""

from fastapi import FastAPI

from app.api import health
from app.config import APP_NAME, APP_VERSION

API_PREFIX = "/api"


# Arma la aplicación FastAPI y registra los routers bajo /api.
def create_app() -> FastAPI:
    """Crea la aplicación con todos sus routers."""
    app = FastAPI(title=f"{APP_NAME} API", version=APP_VERSION)
    app.include_router(health.router, prefix=API_PREFIX)
    return app


app = create_app()
