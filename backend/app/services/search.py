"""Búsqueda híbrida del asistente (recorrido Descubrir).

1. Los filtros estructurados (categoría, marca, precio, stock, activos) se resuelven en SQL: precio y stock nunca
   salen del índice (D-06).
2. Entre esos candidatos, Chroma ordena por similitud con la consulta (embedding de bge-m3) y se toman los top_k.
3. Si el índice está vacío u Ollama no responde, se ordena por coincidencia de palabras + rating (`semantic=False`):
   la búsqueda sigue funcionando, peor, en vez de fallar.

Si la consulta nombra una sola categoría y no vino una explícita, se filtra por esa categoría: la similitud sola
devolvía mouses para "monitors" cuando ningún monitor cumplía el presupuesto (D-31). "Los más baratos" se resuelve
ordenando por precio en SQL, no por similitud.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Product, ProductSpec
from app.rag.embeddings import EmbeddingError
from app.rag.ingest import SearchIndex
from app.rag.vector_store import VectorStoreError
from app.schemas.catalog import ProductSummary
from app.services import catalog
from app.services.catalog import MAX_PRICE_FILTER, CatalogError, CatalogScope
from app.services.stock_rules import to_cents

logger = logging.getLogger("mercanova.search")

DEFAULT_TOP_K = 5
MAX_TOP_K = 10
MAX_QUERY_CHARS = 200
WORD_PATTERN = re.compile(r"[a-z0-9]+")
GAMING_USE = re.compile(r"\b(?:gaming|gamer|jugar|juegos)\b", re.IGNORECASE)
# Formas en singular que no salen de sacar la "s" final del nombre de la categoría.
IRREGULAR_SINGULARS = {"mice": "mouse"}
CATEGORY_ALIASES = {"mice": ("ratón", "raton", "ratones"), "laptops": ("notebook",)}
# «Computadora» es genérico: cuenta si se pide como artículo y no si solo describe para qué sirve un accesorio.
COMPUTER_REQUEST = re.compile(
    r"(?:^|\b(?:necesito|preciso|busco|quiero|recomend[aá]me)\s+)"
    r"(?:(?:un|una|unos|unas)\s+)?(?:computador(?:a|as|es)?|ordenador(?:es)?)\b"
    r"(?!\s+(?:de\s+(?:escritorio|mesa|sobremesa)|fij[oa]s?))",
    re.IGNORECASE,
)
# Términos de uso no identifican por sí solos el tipo de producto.
USAGE_WORDS = frozenset({
    "a", "an", "and", "the", "for", "with", "without", "gaming", "game", "games",
    "office", "work", "music", "travel", "portable", "cheap", "best", "good", "use",
})

SortOrder = Literal["relevance", "price_asc", "price_desc"]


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
    category: str | None = None  # categoría aplicada (la pedida o la inferida de la consulta)


# Busca productos por necesidad en lenguaje natural, dentro de los filtros dados.
def search_products(
    db: Session,
    query: str,
    scope: CatalogScope,
    *,
    top_k: int = DEFAULT_TOP_K,
    sort: SortOrder = "relevance",
    for_air_travel: bool = False,
    recommended_use: str | None = None,
    target_price: float | None = None,
    left_handed: bool = False,
    index: SearchIndex | None = None,
    index_factory: Callable[[], SearchIndex] | None = None,
) -> SearchOutcome:
    """Devuelve hasta top_k productos activos que cumplen los filtros, los más parecidos a `query` (o los más
    baratos / caros según `sort`) primero."""
    query = query.strip()
    if not query:
        raise CatalogError("La búsqueda necesita un texto: describí qué producto buscás.")
    if len(query) > MAX_QUERY_CHARS:
        raise CatalogError(f"La búsqueda no puede superar {MAX_QUERY_CHARS} caracteres.")
    if not 1 <= top_k <= MAX_TOP_K:
        raise CatalogError(f"top_k tiene que estar entre 1 y {MAX_TOP_K}.")
    if target_price is not None and not 0 <= target_price <= MAX_PRICE_FILTER:
        raise CatalogError("El precio objetivo tiene que estar dentro del rango de precios del catálogo.")
    categories = _check_known_names(db, scope)
    mentioned_categories = categories_in_query(query, categories)
    if not scope.category:
        scope = replace(scope, category=mentioned_categories[0] if len(mentioned_categories) == 1 else None)
    if scope.category and scope.category.casefold() == "laptops" and GAMING_USE.search(query):
        recommended_use = "gaming"

    candidates = catalog.scoped_summaries(db, replace(scope, include_inactive=False))
    if left_handed and scope.category and scope.category.casefold() == "mice":
        compatible = set(db.scalars(
            select(ProductSpec.product_id).where(
                ProductSpec.product_id.in_(list(candidates)),
                ProductSpec.attribute_name.ilike("shape"),
                ProductSpec.value_text.ilike("ambidextrous"),
            )
        ))
        candidates = {pid: item for pid, item in candidates.items() if pid in compatible}
    # Cuando no se identifica la categoría, un presupuesto jamás debe ordenar todo el catálogo.
    if scope.category is None and mentioned_categories:
        candidates = {pid: item for pid, item in candidates.items() if item.category in mentioned_categories}
    elif scope.category is None:
        words = {word for word in WORD_PATTERN.findall(query.lower()) if word not in USAGE_WORDS and len(word) > 2}
        if words:
            candidates = {
                pid: item for pid, item in candidates.items()
                if all(
                    re.search(rf"\b{re.escape(word)}s?\b", " ".join(
                        (item.name, item.brand, item.category, item.subcategory, item.short_description)
                    ).lower())
                    for word in words
                )
            }
    filter_use = for_air_travel or recommended_use is not None
    details = _usage_texts(db, list(candidates)) if filter_use else {}
    if for_air_travel:
        candidates = {pid: summary for pid, summary in candidates.items() if supports_air_travel(*details[pid])}
    if recommended_use is not None:
        use = recommended_use.casefold()
        candidates = {
            pid: summary for pid, summary in candidates.items()
            if use in {label.casefold() for label in details[pid][0]} and use not in {label.casefold() for label in details[pid][1]}
        }
    if not candidates:
        return SearchOutcome(hits=[], semantic=False, total_candidates=0, notes=["No se encontraron productos que coincidan con la búsqueda y los filtros."], category=scope.category)

    if target_price is not None:
        target_cents = to_cents(target_price)
        ordered_ids = [
            item.product_id for item in sorted(
                candidates.values(), key=lambda item: (abs(to_cents(item.current_price) - target_cents), item.current_price, item.product_id),
            )[:top_k]
        ]
        semantic = False
    elif sort == "relevance":
        ordered_ids, semantic = _semantic_order(query, list(candidates), top_k, index, index_factory)
        if ordered_ids is None:
            ordered_ids = _keyword_order(query, candidates)[:top_k]
    else:
        ordered_ids, semantic = _price_order(candidates, descending=sort == "price_desc")[:top_k], False
    if not filter_use:
        details = _usage_texts(db, ordered_ids)
    hits = [SearchHit(summary=candidates[pid], recommended_for=details[pid][0], not_recommended_for=details[pid][1]) for pid in ordered_ids]
    return SearchOutcome(hits=hits, semantic=semantic, total_candidates=len(candidates), category=scope.category)


# Exige evidencia de uso en viajes y respeta la advertencia más específica de la ficha.
def supports_air_travel(recommended: list[str], discouraged: list[str]) -> bool:
    """Indica si se puede recomendar el producto para este uso."""
    return bool({"travel", "air travel"} & {use.casefold() for use in recommended}) and not (
        {"travel", "air travel"} & {use.casefold() for use in discouraged}
    )


# Valida que la categoría y las marcas existan, para que el modelo corrija el filtro en vez de recibir "nada".
def _check_known_names(db: Session, scope: CatalogScope) -> list[str]:
    """Lanza CatalogError con los nombres válidos si un filtro no coincide; devuelve las categorías válidas."""
    categories, brands = catalog.known_names(db)
    if scope.category and scope.category.strip().lower() not in {c.lower() for c in categories}:
        raise CatalogError(f"La categoría '{scope.category}' no existe. Categorías válidas: {', '.join(categories)}.", data={"categories": categories})
    known_brands = {b.lower() for b in brands}
    for brand in (scope.brand, *scope.exclude_brands):
        if brand and brand.strip().lower() not in known_brands:
            raise CatalogError(f"La marca '{brand}' no existe. Marcas válidas: {', '.join(brands)}.", data={"brands": brands})
    return categories


# Detecta si la consulta nombra exactamente una categoría del catálogo ("monitors", "a mouse").
def category_in_query(query: str, categories: list[str]) -> str | None:
    """Devuelve la categoría nombrada en la consulta, o None si no nombra ninguna o nombra más de una."""
    found = categories_in_query(query, categories)
    return found[0] if len(found) == 1 else None


# Identifica menciones al catálogo en el texto de la búsqueda.
def categories_in_query(query: str, categories: list[str]) -> list[str]:
    """Devuelve las categorías nombradas y reconoce los nombres habituales en español."""
    text = query.lower()
    return [
        category for category in categories
        if any(re.search(rf"\b{re.escape(term)}s?\b", text) for term in _category_terms(category))
        or (category.casefold() == "laptops" and COMPUTER_REQUEST.search(text))
    ]


# Formas en que una consulta en inglés puede nombrar la categoría: plural, singular e irregulares.
def _category_terms(category: str) -> set[str]:
    """Devuelve {"monitors", "monitor"} para "Monitors" o {"mice", "mouse"} para "Mice"."""
    plural = category.lower()
    return {plural, plural.removesuffix("s"), IRREGULAR_SINGULARS.get(plural, plural), *CATEGORY_ALIASES.get(plural, ())}


# Orden por precio actual (de SQLite), con el ID para desempatar.
def _price_order(candidates: dict[str, ProductSummary], *, descending: bool) -> list[str]:
    """Devuelve los IDs del más barato al más caro (o al revés)."""
    sign = -1 if descending else 1
    return [s.product_id for s in sorted(candidates.values(), key=lambda s: (sign * s.current_price, s.product_id))]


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
