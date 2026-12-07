"""Embeddings de texto con Ollama (`bge-m3`, multilingüe: consultas en español, catálogo en inglés).

La interfaz `Embedder` permite usar vectores fijos en los tests, sin Ollama.
"""

from collections.abc import Sequence
from typing import Protocol

import ollama

from app.errors import ServiceUnavailableError

EMBED_BATCH_SIZE = 32


class EmbeddingError(ServiceUnavailableError):
    """No se pudieron calcular embeddings (Ollama caído o modelo sin descargar)."""


class Embedder(Protocol):
    """Convierte textos en vectores."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Devuelve un vector por texto, en el mismo orden."""
        ...


class OllamaEmbedder:
    """Embedder sobre la API de Ollama."""

    def __init__(self, base_url: str, model: str, timeout_seconds: float = 60.0, *, keep_alive: str | None = None, use_gpu: bool = True) -> None:
        if not model.strip():
            raise EmbeddingError("EMBEDDING_MODEL está vacío. Configuralo en .env (ver .env.example).")
        self.model = model
        self.keep_alive = keep_alive
        # En CPU (num_gpu=0) bge-m3 no compite por la VRAM con el modelo de chat: con una GPU chica, cargarlo en la GPU
        # desalojaba a qwen y la pregunta siguiente lo recargaba (D-32).
        self._options = None if use_gpu else {"num_gpu": 0}
        self._client = ollama.Client(host=base_url, timeout=timeout_seconds)

    # Calcula los embeddings en lotes; cualquier falla de Ollama se convierte en EmbeddingError.
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Devuelve un vector por texto."""
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = list(texts[start : start + EMBED_BATCH_SIZE])
            try:
                response = self._client.embed(model=self.model, input=batch, options=self._options, keep_alive=self.keep_alive)
            except Exception as error:  # noqa: BLE001  (conexión, timeout, modelo inexistente: todo es "no disponible")
                raise EmbeddingError(f"No se pudieron calcular embeddings con '{self.model}' en Ollama. Verificá que Ollama esté levantado y el modelo descargado.") from error
            vectors.extend([list(map(float, vector)) for vector in response.embeddings])
        if len(vectors) != len(texts):
            raise EmbeddingError(f"Ollama devolvió {len(vectors)} embeddings para {len(texts)} textos.")
        return vectors
