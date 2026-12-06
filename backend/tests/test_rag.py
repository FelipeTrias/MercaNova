"""Tests del RAG: document_builder, vector_store, ingest e índice al arrancar (sin Ollama)."""

from dataclasses import replace

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.models import Product
from app.rag.document_builder import build_catalog_documents
from app.rag.embeddings import EmbeddingError, OllamaEmbedder
from app.rag.ingest import ensure_index, index_with_retries, ingest_catalog
from app.rag.vector_store import ProductVectorStore, VectorStoreError
from tests.catalog_data import seed_small_catalog
from tests.rag_fakes import BrokenEmbedder, BrokenStore, KeywordEmbedder, memory_index


@pytest.fixture
def db(db_session: Session) -> Session:
    seed_small_catalog(db_session)
    return db_session


def test_documento_tiene_contenido_estatico_y_nunca_precio_ni_stock(db: Session) -> None:
    docs = {doc.product_id: doc for doc in build_catalog_documents(db)}

    monitor = docs["MN-MON-0001"].text
    assert "Product: Flux Vision 24 Monitor" in monitor
    assert "Screen size: 24 in" in monitor
    assert "Recommended for: office work" in monitor
    assert "250" not in monitor and "price" not in monitor.lower() and "stock" not in monitor.lower()
    assert docs["MN-MON-0001"].metadata == {"product_id": "MN-MON-0001", "category": "Monitors", "brand": "TestBrand", "active": True}


def test_documento_no_embebe_not_recommended_for(db: Session) -> None:
    text = {doc.product_id: doc.text for doc in build_catalog_documents(db)}["MN-HEA-0001"]

    assert "gaming" not in text.lower()


def test_documentos_incluyen_inactivos(db: Session) -> None:
    assert len(build_catalog_documents(db)) == db.query(Product).count() == 5


def test_ingest_indexa_todos_los_productos_y_es_idempotente(db: Session) -> None:
    index = memory_index()

    first = ingest_catalog(db, index)
    second = ingest_catalog(db, index)

    assert first.status == "indexed" and first.indexed == 5
    assert second.total == 5


def test_ensure_index_solo_indexa_si_faltan_productos(db: Session) -> None:
    embedder = KeywordEmbedder()
    index = memory_index(embedder)

    assert ensure_index(db, index).status == "indexed"
    assert ensure_index(db, index).status == "skipped"
    assert len(embedder.calls) == 1


def test_ensure_index_con_ollama_caido_no_lanza(db: Session) -> None:
    result = ensure_index(db, memory_index(BrokenEmbedder()))

    assert result.status == "unavailable"
    assert result.total == 0


def test_index_with_retries_reintenta_hasta_que_ollama_responde(engine: Engine) -> None:
    with Session(engine) as session:
        seed_small_catalog(session)
    good = memory_index()
    indexes = iter([memory_index(BrokenEmbedder()), good])
    sleeps: list[float] = []

    result = index_with_retries(engine, lambda: next(indexes), max_attempts=3, retry_seconds=1, sleep=sleeps.append)

    assert result.status == "indexed"
    assert sleeps == [1]
    assert good.store.count() == 5


def test_index_with_retries_se_rinde_despues_del_maximo(engine: Engine) -> None:
    with Session(engine) as session:
        seed_small_catalog(session)

    result = index_with_retries(engine, lambda: memory_index(BrokenEmbedder()), max_attempts=2, retry_seconds=0, sleep=lambda _s: None)

    assert result.status == "unavailable"


def test_vector_store_filtra_por_ids_y_valida_argumentos(db: Session) -> None:
    index = memory_index()
    ingest_catalog(db, index)
    vector = KeywordEmbedder().embed(["gaming headphones"])[0]

    hits = index.store.query(vector, 5, ["MN-HEA-0001", "MN-MON-0001"])

    assert {h.product_id for h in hits} == {"MN-HEA-0001", "MN-MON-0001"}
    assert index.store.query(vector, 5, []) == []
    with pytest.raises(ValueError):
        index.store.query(vector, 0, ["MN-HEA-0001"])
    with pytest.raises(VectorStoreError):
        index.store.upsert(build_catalog_documents(db), [])


def test_ollama_embedder_sin_servidor_lanza_embedding_error() -> None:
    embedder = OllamaEmbedder("http://127.0.0.1:9", "bge-m3", timeout_seconds=2)

    with pytest.raises(EmbeddingError, match="Ollama"):
        embedder.embed(["hola"])
    assert embedder.embed([]) == []


def test_ensure_index_reindexa_si_faltan_ids_aunque_la_cantidad_alcance(db: Session) -> None:
    index = memory_index()
    ingest_catalog(db, index)
    index.store.delete(["MN-MON-0001"])
    stale = build_catalog_documents(db)[0]
    index.store.upsert([replace(stale, product_id="MN-OLD-0001")], [[0.0] * 10 + [0.1]])  # misma cantidad, otro id

    result = ensure_index(db, index)

    assert result.status == "indexed"
    assert "MN-MON-0001" in index.store.ids()


def test_ensure_index_con_chroma_roto_no_lanza(db: Session) -> None:
    result = ensure_index(db, memory_index(store=BrokenStore()))

    assert result.status == "unavailable"


def test_vector_store_convierte_errores_de_chroma(db: Session) -> None:
    store = ProductVectorStore(_ExplodingCollection())  # type: ignore[arg-type]

    with pytest.raises(VectorStoreError, match="Chroma"):
        store.count()
    with pytest.raises(VectorStoreError, match="Chroma"):
        store.query([0.1], 1, ["MN-MON-0001"])


class _ExplodingCollection:
    def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
        def fail(*_args: object, **_kwargs: object) -> None:
            raise RuntimeError("disco bloqueado")

        return fail
