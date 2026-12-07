"""Ingesta del catálogo a Chroma desde SQLite (D-17) y acceso al índice por defecto.

- `ingest_catalog`: arma los documentos, calcula embeddings con bge-m3 y los guarda (upsert, idempotente).
- `ensure_index`: ingesta solo si al índice le faltan productos. Corre en el seed y al arrancar el backend.
- `start_background_indexing`: al arrancar, indexa en un hilo aparte con reintentos, para que la API levante
  enseguida aunque Ollama todavía esté descargando `bge-m3` (D-26). Mientras tanto la búsqueda usa texto simple.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Product
from app.ollama_models import wait_for_models
from app.rag.document_builder import build_catalog_documents
from app.rag.embeddings import Embedder, EmbeddingError, OllamaEmbedder
from app.rag.vector_store import ProductVectorStore, VectorStoreError, open_persistent_store

logger = logging.getLogger("mercanova.rag")
# Cargar bge-m3 en frío en CPU llegó a tardar 375 s; si el cliente corta antes, Ollama cancela la carga (D-42).
EMBEDDINGS_WARM_UP_TIMEOUT_SECONDS = 1800.0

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
    return SearchIndex(embedder=default_embedder(), store=open_persistent_store(get_settings().chroma_path))


# Embedder de la configuración, sin abrir Chroma (la precarga no tiene que competir con la indexación por el store).
def default_embedder(timeout_seconds: float | None = None) -> OllamaEmbedder:
    """Devuelve el OllamaEmbedder con el modelo, keep_alive y dispositivo de la configuración."""
    settings = get_settings()
    return OllamaEmbedder(
        settings.ollama_base_url,
        settings.embedding_model,
        timeout_seconds=timeout_seconds or settings.llm_timeout_seconds,
        keep_alive=settings.llm_keep_alive,
        use_gpu=settings.embedding_use_gpu,
    )


# Indexa todos los productos de la base.
def ingest_catalog(db: Session, index: SearchIndex) -> IngestResult:
    """Construye documentos, calcula embeddings y hace upsert; propaga EmbeddingError."""
    documents = build_catalog_documents(db)
    embeddings = index.embedder.embed([doc.text for doc in documents])
    index.store.upsert(documents, embeddings)
    logger.info("Índice RAG construido: %s productos", len(documents))
    return IngestResult(status="indexed", indexed=len(documents), total=index.store.count())


# Indexa si al índice le falta algún producto de la base (vacío o desactualizado). Nunca lanza por Ollama o Chroma.
def ensure_index(db: Session, index: SearchIndex) -> IngestResult:
    """Devuelve skipped si ya está completo, indexed si lo armó, unavailable si Ollama no respondió."""
    product_ids = set(db.scalars(select(Product.product_id)).all())
    try:
        indexed_ids = index.store.ids()
        if product_ids and product_ids <= indexed_ids:
            return IngestResult(status="skipped", indexed=0, total=len(indexed_ids))
        return ingest_catalog(db, index)
    except (EmbeddingError, VectorStoreError) as error:
        logger.warning("No se pudo construir el índice RAG: %s", error)
        return IngestResult(status="unavailable", indexed=0, total=0)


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


# Carga el modelo de embeddings con una consulta de prueba: la primera búsqueda no paga la carga (~45 s en frío, D-32).
def warm_up_embeddings(embedder: Embedder | None = None) -> bool:
    """Devuelve True si el modelo respondió. Nunca lanza: sin embeddings la búsqueda usa texto simple.

    Usa un embedder propio y no `get_search_index()`: abrir Chroma desde dos hilos a la vez (este y la indexación)
    rompe el cliente de Chroma (`KeyError` con la ruta del store) y las dos cosas fallan.
    """
    try:
        # Timeout propio: cargar bge-m3 en frío mientras se carga el modelo de chat tarda más que una consulta (~50 s).
        (embedder or default_embedder(timeout_seconds=EMBEDDINGS_WARM_UP_TIMEOUT_SECONDS)).embed(["warm up"])
    except EmbeddingError as error:
        logger.warning("No se pudo precargar el modelo de embeddings: %s", error)
        return False
    logger.info("Modelo de embeddings precargado.")
    return True


# Lanza la indexación en segundo plano para no demorar el arranque de la API.
def start_background_indexing(engine: Engine) -> threading.Thread:
    """Devuelve el hilo (daemon) que indexa."""
    thread = threading.Thread(target=_safe_index, args=(engine,), name="rag-indexing", daemon=True)
    thread.start()
    return thread


# Espera a que bge-m3 esté descargado y lo carga con margen largo antes de los reintentos (D-42): si no, se agotaban
# durante la descarga, y en CPU el timeout de 60 s de cada intento cancelaba la carga en frío.
def _safe_index(engine: Engine) -> None:
    settings = get_settings()
    try:
        wait_for_models(settings.ollama_base_url, [settings.embedding_model], warn_after_seconds=settings.ollama_models_warn_seconds)
        warm_up_embeddings()
        index_with_retries(engine)
    except Exception:  # noqa: BLE001  (un error del índice nunca tira abajo la API)
        logger.exception("Falló la indexación del catálogo en segundo plano.")
