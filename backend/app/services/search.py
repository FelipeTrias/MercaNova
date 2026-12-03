"""Búsqueda híbrida del asistente (recorrido Descubrir).

1. Los filtros estructurados (categoría, marca, precio, stock, activos) se resuelven en SQL: precio y stock nunca
   salen del índice (D-06).
2. Entre esos candidatos, Chroma ordena por similitud con la consulta (embedding de bge-m3) y se toman los top_k.
3. Si el índice está vacío u Ollama no responde, se ordena por coincidencia de palabras + rating (`semantic=False`):
   la búsqueda sigue funcionando, peor, en vez de fallar.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Product
from app.rag.embeddings import EmbeddingError
from app.rag.ingest import SearchIndex
from app.rag.vector_store import VectorStoreError
from app.schemas.catalog import ProductSummary
from app.services import catalog
from app.services.catalog import CatalogError, CatalogScope

logger = logging.getLogger("mercanova.search")

DEFAULT_TOP_K = 5
MAX_TOP_K = 10
MAX_QUERY_CHARS = 200
WORD_PATTERN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class SearchHit:
    """Producto encontrado con los textos de uso que el modelo necesita para explicar la recomendación."""

    summary: ProductSummary
    recommended_for: list[str]
    not_recommended_for: list[str]


@dataclass(frozen=True)
class SearchOutcome:
    """Resultado de la búsqueda: productos en orden y si se usó similitud semántica."""

    hits: list[SearchHit]
    semantic: bool
    total_candidates: int
    notes: list[str] = field(default_factory=list)


# Busca productos por necesidad en lenguaje natural, dentro de los filtros dados.
def search_products(
    db: Session,
    query: str,
    scope: CatalogScope,
    *,
    top_k: int = DEFAULT_TOP_K,
    index: SearchIndex | None = None,
    index_factory: Callable[[], SearchIndex] | None = None,
) -> SearchOutcome:
    """Devuelve hasta top_k productos activos que cumplen los filtros, los más parecidos a `query` primero."""
    query = query.strip()
    if not query:
        raise CatalogError("La búsqueda necesita un texto: describí qué producto buscás.")
    if len(query) > MAX_QUERY_CHARS:
        raise CatalogError(f"La búsqueda no puede superar {MAX_QUERY_CHARS} caracteres.")
    if not 1 <= top_k <= MAX_TOP_K:
        raise CatalogError(f"top_k tiene que estar entre 1 y {MAX_TOP_K}.")
    _check_known_names(db, scope)

    candidates = catalog.scoped_summaries(db, replace(scope, include_inactive=False))
    if not candidates:
        return SearchOutcome(hits=[], semantic=False, total_candidates=0, notes=["Ningún producto cumple los filtros."])

    ordered_ids, semantic = _semantic_order(query, list(candidates), top_k, index, index_factory)
    if ordered_ids is None:
        ordered_ids = _keyword_order(query, candidates)[:top_k]
    details = _usage_texts(db, ordered_ids)
    hits = [SearchHit(summary=candidates[pid], recommended_for=details[pid][0], not_recommended_for=details[pid][1]) for pid in ordered_ids]
    return SearchOutcome(hits=hits, semantic=semantic, total_candidates=len(candidates))


# Valida que la categoría y la marca existan, para que el modelo corrija el filtro en vez de recibir "nada".
def _check_known_names(db: Session, scope: CatalogScope) -> None:
    """Lanza CatalogError con los nombres válidos si el filtro no coincide con ninguno."""
    categories, brands = catalog.known_names(db)
    if scope.category and scope.category.strip().lower() not in {c.lower() for c in categories}:
        raise CatalogError(f"La categoría '{scope.category}' no existe. Categorías válidas: {', '.join(categories)}.", data={"categories": categories})
    if scope.brand and scope.brand.strip().lower() not in {b.lower() for b in brands}:
        raise CatalogError(f"La marca '{scope.brand}' no existe. Marcas válidas: {', '.join(brands)}.", data={"brands": brands})


# Ordena los candidatos por similitud en Chroma; devuelve (None, False) si no se puede usar el índice.
def _semantic_order(
    query: str,
    candidate_ids: list[str],
    top_k: int,
    index: SearchIndex | None,
    index_factory: Callable[[], SearchIndex] | None,
) -> tuple[list[str] | None, bool]:
    """Devuelve los IDs más cercanos y True, o (None, False) para usar el orden por palabras."""
    try:
        resolved = index if index is not None else (index_factory() if index_factory is not None else None)
        if resolved is None or resolved.store.count() == 0:
            logger.warning("Índice RAG vacío o sin configurar: búsqueda por palabras.")
            return None, False
        vector = resolved.embedder.embed([query])[0]
        hits = resolved.store.query(vector, top_k, candidate_ids)
    except (EmbeddingError, VectorStoreError) as error:
        logger.warning("Búsqueda semántica no disponible (%s): búsqueda por palabras.", type(error).__name__)
        return None, False
    allowed = set(candidate_ids)
    ordered = [hit.product_id for hit in hits if hit.product_id in allowed]
    if not ordered:  # hay candidatos pero el índice no tiene ninguno: está desactualizado
        logger.warning("El índice RAG no tiene los candidatos de la búsqueda: búsqueda por palabras.")
        return None, False
    return ordered, True


# Orden de respaldo: cantidad de palabras de la consulta presentes en el producto, después rating.
def _keyword_order(query: str, candidates: dict[str, ProductSummary]) -> list[str]:
    """Devuelve los IDs ordenados por coincidencias (desc), rating (desc) e ID."""
    words = set(WORD_PATTERN.findall(query.lower()))

    def score(summary: ProductSummary) -> int:
        text = " ".join([summary.name, summary.brand, summary.category, summary.subcategory, summary.short_description]).lower()
        return sum(1 for word in words if word in text)

    return [s.product_id for s in sorted(candidates.values(), key=lambda s: (-score(s), -s.rating, s.product_id))]


# Lee recommended_for / not_recommended_for de los productos elegidos.
def _usage_texts(db: Session, product_ids: list[str]) -> dict[str, tuple[list[str], list[str]]]:
    """Devuelve {product_id: (recommended_for, not_recommended_for)}."""
    rows = db.execute(
        select(Product.product_id, Product.recommended_for, Product.not_recommended_for).where(Product.product_id.in_(product_ids))
    ).all()
    return {pid: (catalog.split_list(rec), catalog.split_list(not_rec)) for pid, rec, not_rec in rows}
