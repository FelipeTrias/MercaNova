"""Dobles de prueba del RAG: embeddings determinísticos sin Ollama y un índice en memoria."""

import re
import uuid
from collections.abc import Sequence

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.rag.embeddings import EmbeddingError
from app.rag.ingest import SearchIndex
from app.rag.vector_store import ProductVectorStore, open_collection

# Vocabulario chico: cada texto se convierte en el conteo de estas palabras (+1 dimensión para no tener vectores nulos).
VOCABULARY = ("headphones", "calls", "gaming", "monitor", "office", "travel", "mouse", "keyboard", "noise", "photo")
WORD = re.compile(r"[a-z]+")


class KeywordEmbedder:
    """Vectores fijos por texto: mismas palabras del vocabulario → vectores parecidos."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Devuelve un vector de conteos por texto."""
        self.calls.append(list(texts))
        vectors = []
        for text in texts:
            words = WORD.findall(text.lower())
            vectors.append([float(sum(1 for w in words if w.startswith(term))) for term in VOCABULARY] + [0.1])
        return vectors


class BrokenEmbedder:
    """Simula Ollama caído."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Siempre falla como Ollama no disponible."""
        raise EmbeddingError("Ollama no responde (test).")


# Store en memoria con una colección única por test (EphemeralClient comparte estado dentro del proceso).
def memory_store() -> ProductVectorStore:
    """Devuelve un ProductVectorStore vacío y aislado."""
    client = chromadb.EphemeralClient(settings=ChromaSettings(anonymized_telemetry=False))
    return open_collection(client, name=f"test-{uuid.uuid4().hex}")


def memory_index(embedder: object | None = None) -> SearchIndex:
    """SearchIndex con KeywordEmbedder (o el dado) y store vacío."""
    return SearchIndex(embedder=embedder or KeywordEmbedder(), store=memory_store())  # type: ignore[arg-type]
