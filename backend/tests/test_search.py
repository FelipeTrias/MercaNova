"""Tests de la búsqueda híbrida (services/search.py): filtros en SQL + similitud en Chroma."""

import pytest
from sqlalchemy.orm import Session

from app.rag.ingest import ingest_catalog
from app.services.catalog import CatalogError, CatalogScope
from app.services.search import search_products
from tests.catalog_data import seed_small_catalog
from tests.rag_fakes import BrokenEmbedder, BrokenStore, memory_index


@pytest.fixture
def db(db_session: Session) -> Session:
    seed_small_catalog(db_session)
    return db_session


@pytest.fixture
def index(db: Session):  # type: ignore[no-untyped-def]
    built = memory_index()
    ingest_catalog(db, built)
    return built


def _ids(outcome) -> list[str]:  # type: ignore[no-untyped-def]
    return [hit.summary.product_id for hit in outcome.hits]


def test_ordena_por_similitud_semantica(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones for office calls", CatalogScope(), index=index)

    assert outcome.semantic is True
    assert _ids(outcome)[0] == "MN-HEA-0001"
    assert outcome.hits[0].recommended_for == ["office work", "video calls"]
    assert outcome.hits[0].not_recommended_for == ["gaming"]


def test_filtros_sql_se_aplican_antes_de_la_similitud(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones for office calls", CatalogScope(max_price=100, in_stock=True), index=index)

    assert _ids(outcome) == ["MN-HEA-0002"]  # el de oficina cuesta 150 y el barato no tiene stock


def test_nunca_devuelve_inactivos_y_respeta_top_k(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones", CatalogScope(), index=index, top_k=2)

    assert len(outcome.hits) == 2
    assert "MN-HEA-0009" not in _ids(search_products(db, "retired headphones", CatalogScope(), index=index))


def test_precio_y_stock_salen_de_sqlite(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    hit = search_products(db, "monitor", CatalogScope(category="Monitors"), index=index).hits[0]

    assert hit.summary.current_price == 250.0
    assert hit.summary.available == 10


def test_sin_candidatos_devuelve_lista_vacia(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "monitor", CatalogScope(max_price=1), index=index)

    assert outcome.hits == []
    assert outcome.total_candidates == 0


def test_con_ollama_caido_usa_busqueda_por_palabras(db: Session) -> None:
    outcome = search_products(db, "gaming headphones", CatalogScope(), index=memory_index(BrokenEmbedder()))

    assert outcome.semantic is False
    assert _ids(outcome)[0] == "MN-HEA-0002"


def test_con_indice_vacio_usa_busqueda_por_palabras(db: Session) -> None:
    outcome = search_products(db, "monitor", CatalogScope(), index=memory_index())

    assert outcome.semantic is False
    assert _ids(outcome)[0] == "MN-MON-0001"


@pytest.mark.parametrize(
    ("query", "scope", "message"),
    [
        ("   ", CatalogScope(), "texto"),
        ("headphones", CatalogScope(category="Auriculares"), "Categorías válidas: Headphones, Monitors"),
        ("headphones", CatalogScope(brand="Sony"), "Marcas válidas"),
        ("headphones", CatalogScope(min_price=200, max_price=100), "mínimo"),
    ],
)
def test_errores_de_validacion(db: Session, index, query: str, scope: CatalogScope, message: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CatalogError, match=message):
        search_products(db, query, scope, index=index)


def test_top_k_fuera_de_rango(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CatalogError):
        search_products(db, "headphones", CatalogScope(), index=index, top_k=0)


def test_si_chroma_falla_usa_busqueda_por_palabras(db: Session) -> None:
    index = memory_index(store=BrokenStore())

    outcome = search_products(db, "headphones", CatalogScope(), index=index)

    assert outcome.semantic is False
    assert outcome.hits


def test_indice_parcial_sin_los_candidatos_usa_busqueda_por_palabras(db: Session) -> None:
    index = memory_index()
    ingest_catalog(db, index)
    index.store.delete(["MN-MON-0001"])  # el índice quedó desactualizado: le falta un candidato

    outcome = search_products(db, "monitor", CatalogScope(category="Monitors"), index=index)

    assert outcome.semantic is False
    assert _ids(outcome) == ["MN-MON-0001"]
