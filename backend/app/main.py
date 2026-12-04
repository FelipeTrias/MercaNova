"""Punto de entrada de la API de MercaNova (FastAPI)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.api import catalog, chat, commerce, health
from app.api.errors import register_error_handlers
from app.config import APP_NAME, APP_VERSION, get_settings
from app.db.session import get_engine, init_db
from app.observability.logging import configure_logging
from app.rag.ingest import start_background_indexing
from app.seed.seed import run_seed

API_PREFIX = "/api"

logger = logging.getLogger("mercanova")


# Al arrancar: crea las tablas, carga el Excel si la base está vacía (idempotente) e indexa el catálogo en Chroma.
@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Inicializa la base antes de aceptar requests."""
    configure_logging(get_settings().log_level)  # logs JSON en stdout (D-24)
    engine = get_engine()
    init_db(engine)
    with Session(engine) as session:
        result = run_seed(session, get_settings().dataset_path)
    logger.info("Seed al arrancar: %s", result.status)
    start_background_indexing(engine)  # índice RAG si está vacío, sin demorar el arranque (D-26)
    yield


# Arma la aplicación FastAPI y registra los routers bajo /api.
def create_app(run_startup: bool = True) -> FastAPI:
    """Crea la aplicación; con run_startup=False (tests) no toca la base real al arrancar."""
    app = FastAPI(title=f"{APP_NAME} API", version=APP_VERSION, lifespan=lifespan if run_startup else None)
    register_error_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(catalog.router, prefix=API_PREFIX)
    app.include_router(commerce.router, prefix=API_PREFIX)
    app.include_router(chat.router, prefix=API_PREFIX)
    # Cada recorrido registra acá su router: catalog (Descubrir), chat/voice (Asistir), cart/checkout/orders (Comprar).
    return app


app = create_app()
