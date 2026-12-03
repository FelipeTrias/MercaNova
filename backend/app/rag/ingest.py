"""Ingesta del catálogo a Chroma desde SQLite (D-17) y acceso al índice por defecto.

- `ingest_catalog`: arma los documentos, calcula embeddings con bge-m3 y los guarda (upsert, idempotente).
- `ensure_index`: ingesta solo si al índice le faltan productos. Corre en el seed y al arrancar el backend.
- `start_background_indexing`: al arrancar, indexa en un hilo aparte con reintentos, para que la API levante
  enseguida aunque Ollama todavía esté descargando `bge-m3` (D-25). Mientras tanto la búsqueda usa texto simple.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Product
from app.rag.document_builder import build_catalog_documents
from app.rag.embeddings import Embedder, EmbeddingError, OllamaEmbedder
from app.rag.vector_store import ProductVectorStore, open_persistent_store

logger = logging.getLogger("mercanova.rag")

BACKGROUND_MAX_ATTEMPTS = 40
BACKGROUND_RETRY_SECONDS = 15.0


@dataclass(frozen=True)
class SearchIndex:
    """Lo que necesita la búsqueda semántica: cómo embeber la consulta y dónde buscar."""

    embedder: Embedder
    store: ProductVectorStore


@dataclass(frozen=True)
class IngestResult:
    """Qué hizo la ingesta y cuántos documentos hay en el índice."""

    status: Literal["indexed", "skipped", "unavailable"]
    indexed: int
    total: int


# Índice por defecto, armado desde la configuración (una sola instancia por proceso).
@lru_cache
def get_search_index() -> SearchIndex:
    """Devuelve el SearchIndex con OllamaEmbedder y el store persistente en CHROMA_PATH."""
    settings = get_settings()
    return SearchIndex(
        embedder=OllamaEmbedder(settings.ollama_base_url, settings.embedding_model, timeout_seconds=settings.llm_timeout_seconds),
        store=open_persistent_store(settings.chroma_path),
    )


# Indexa todos los productos de la base.
def ingest_catalog(db: Session, index: SearchIndex) -> IngestResult:
    """Construye documentos, calcula embeddings y hace upsert; propaga EmbeddingError."""
    documents = build_catalog_documents(db)
    embeddings = index.embedder.embed([doc.text for doc in documents])
    index.store.upsert(documents, embeddings)
    logger.info("Índice RAG construido: %s productos", len(documents))
    return IngestResult(status="indexed", indexed=len(documents), total=index.store.count())


# Indexa solo si al índice le faltan productos (vacío o base recargada). Nunca lanza por Ollama caído.
def ensure_index(db: Session, index: SearchIndex) -> IngestResult:
    """Devuelve skipped si ya está completo, indexed si lo armó, unavailable si Ollama no respondió."""
    products = db.scalar(select(func.count()).select_from(Product)) or 0
    current = index.store.count()
    if products > 0 and current >= products:
        return IngestResult(status="skipped", indexed=0, total=current)
    try:
        return ingest_catalog(db, index)
    except EmbeddingError as error:
        logger.warning("No se pudo construir el índice RAG: %s", error.message)
        return IngestResult(status="unavailable", indexed=0, total=current)


# Reintenta ensure_index hasta que Ollama responda (al arrancar el backend, en un hilo aparte).
def index_with_retries(
    engine: Engine,
    index_factory: Callable[[], SearchIndex] = get_search_index,
    *,
    max_attempts: int = BACKGROUND_MAX_ATTEMPTS,
    retry_seconds: float = BACKGROUND_RETRY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> IngestResult:
    """Devuelve el último resultado; se detiene al primer resultado distinto de unavailable."""
    if max_attempts < 1:
        raise ValueError("max_attempts tiene que ser al menos 1.")
    result = IngestResult(status="unavailable", indexed=0, total=0)
    for attempt in range(1, max_attempts + 1):
        with Session(engine) as session:
            result = ensure_index(session, index_factory())
        if result.status != "unavailable":
            return result
        if attempt < max_attempts:
            sleep(retry_seconds)
    logger.error("El índice RAG no se pudo construir después de %s intentos: la búsqueda usa texto simple.", max_attempts)
    return result


# Lanza la indexación en segundo plano para no demorar el arranque de la API.
def start_background_indexing(engine: Engine) -> threading.Thread:
    """Devuelve el hilo (daemon) que indexa."""
    thread = threading.Thread(target=_safe_index, args=(engine,), name="rag-indexing", daemon=True)
    thread.start()
    return thread


def _safe_index(engine: Engine) -> None:
    try:
        index_with_retries(engine)
    except Exception:  # noqa: BLE001  (un error del índice nunca tira abajo la API)
        logger.exception("Falló la indexación del catálogo en segundo plano.")
