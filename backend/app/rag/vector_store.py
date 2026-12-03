"""Índice vectorial de productos en Chroma embebido (D-05). Los embeddings los calcula `Embedder`, no Chroma."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings

from app.rag.document_builder import ProductDocument

COLLECTION_NAME = "mercanova_products"
T = TypeVar("T")


class VectorStoreError(Exception):
    """Error al leer o escribir el índice de Chroma."""


@dataclass(frozen=True)
class VectorHit:
    """Resultado de una consulta: producto y distancia coseno (0 = idéntico)."""

    product_id: str
    distance: float


class ProductVectorStore:
    """Colección de Chroma con un documento por producto."""

    def __init__(self, collection: Collection) -> None:
        self._collection = collection

    # Cantidad de documentos indexados.
    def count(self) -> int:
        """Devuelve cuántos productos tiene el índice."""
        return self._call("contar", self._collection.count)

    # IDs de los productos indexados (para detectar un índice desactualizado).
    def ids(self) -> set[str]:
        """Devuelve el conjunto de product_id del índice."""
        return set(self._call("listar", lambda: self._collection.get(include=[]))["ids"])

    # Saca productos del índice (por ejemplo, si se borraron de la base).
    def delete(self, product_ids: Sequence[str]) -> None:
        """Borra los documentos de esos product_id."""
        if product_ids:
            self._call("borrar", lambda: self._collection.delete(ids=list(product_ids)))

    # Inserta o reemplaza documentos con sus vectores (idempotente por product_id).
    def upsert(self, documents: Sequence[ProductDocument], embeddings: Sequence[list[float]]) -> None:
        """Guarda los documentos; lanza VectorStoreError si las longitudes no coinciden."""
        if len(documents) != len(embeddings):
            raise VectorStoreError(f"Hay {len(documents)} documentos y {len(embeddings)} embeddings: tienen que coincidir.")
        if not documents:
            return
        self._call(
            "guardar",
            lambda: self._collection.upsert(
                ids=[doc.product_id for doc in documents],
                embeddings=[list(vector) for vector in embeddings],
                documents=[doc.text for doc in documents],
                metadatas=[dict(doc.metadata) for doc in documents],
            ),
        )

    # Los `top_k` productos más cercanos al vector, restringidos a `product_ids` (filtros ya resueltos en SQL).
    def query(self, embedding: list[float], top_k: int, product_ids: Sequence[str]) -> list[VectorHit]:
        """Devuelve hasta top_k hits ordenados por cercanía."""
        if top_k < 1:
            raise ValueError("top_k tiene que ser al menos 1.")
        if not product_ids:
            return []
        result = self._call(
            "consultar",
            lambda: self._collection.query(
                query_embeddings=[embedding],
                n_results=min(top_k, len(product_ids)),
                where={"product_id": {"$in": list(product_ids)}},
                include=["distances"],
            ),
        )
        ids = result["ids"][0] if result["ids"] else []
        distances = result["distances"][0] if result.get("distances") else [0.0] * len(ids)
        return [VectorHit(product_id=pid, distance=float(dist)) for pid, dist in zip(ids, distances, strict=True)]

    # Corre una operación de Chroma y convierte cualquier error de la librería en VectorStoreError.
    @staticmethod
    def _call(action: str, operation: Callable[[], T]) -> T:
        """Devuelve el resultado de la operación o lanza VectorStoreError."""
        try:
            return operation()
        except Exception as error:  # noqa: BLE001  (índice corrupto, carpeta bloqueada, filtro inválido)
            raise VectorStoreError(f"No se pudo {action} en el índice de Chroma. Si persiste, reconstruilo con `python -m app.seed --reset`.") from error


# Abre (o crea) la colección de productos en un cliente de Chroma.
def open_collection(client: chromadb.ClientAPI, name: str = COLLECTION_NAME) -> ProductVectorStore:
    """Devuelve el store sobre la colección con distancia coseno."""
    collection = client.get_or_create_collection(name=name, embedding_function=None, metadata={"hnsw:space": "cosine"})
    return ProductVectorStore(collection)


# Store persistente en disco (CHROMA_PATH), sin telemetría.
def open_persistent_store(path: str) -> ProductVectorStore:
    """Abre el índice persistido en la carpeta indicada."""
    if not path.strip():
        raise VectorStoreError("CHROMA_PATH está vacío. Configuralo en .env (ver .env.example).")
    client = chromadb.PersistentClient(path=path, settings=ChromaSettings(anonymized_telemetry=False))
    return open_collection(client)


# Borra el índice persistido (lo usa `python -m app.seed --reset`).
def reset_persistent_store(path: str) -> None:
    """Elimina la colección de productos si existe."""
    client = chromadb.PersistentClient(path=path, settings=ChromaSettings(anonymized_telemetry=False))
    if COLLECTION_NAME in [c if isinstance(c, str) else c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION_NAME)
