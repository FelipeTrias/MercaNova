"""Espera a que Ollama tenga descargados los modelos configurados (D-41).

En un clone limpio `ollama-init` tarda ~26 min en bajar qwen2.5:7b y bge-m3, pero el backend arranca apenas Ollama
responde. La precarga (D-32) y la indexación del RAG (D-26) se rendían antes de que terminara la descarga: la primera
pregunta caía en el fallback y la búsqueda quedaba con texto simple hasta reiniciar el backend. Ahora las dos esperan
acá, consultando `/api/tags`, hasta que los modelos aparecen. No hay plazo: en la segunda prueba la descarga tardó
92 min. Pasado `warn_after_seconds` se loguea una vez cómo bajarlos a mano y se sigue esperando.
"""

import logging
import time
from collections.abc import Callable, Iterable

import httpx

logger = logging.getLogger("mercanova.ollama")

MODELS_POLL_SECONDS = 15.0
TAGS_TIMEOUT_SECONDS = 10.0
DEFAULT_TAG = ":latest"


# Ollama guarda "bge-m3" como "bge-m3:latest": un nombre sin tag es el tag latest.
def model_is_listed(model: str, listed: set[str]) -> bool:
    """True si el modelo pedido aparece en la lista de Ollama."""
    wanted = model if ":" in model else f"{model}{DEFAULT_TAG}"
    return wanted in listed


# Nombres de los modelos descargados, o None si Ollama no respondió bien.
def _listed_models(client: httpx.Client) -> set[str] | None:
    try:
        response = client.get("/api/tags")
        response.raise_for_status()
        models = response.json().get("models", [])
    except (httpx.HTTPError, ValueError) as error:
        logger.debug("Ollama todavía no lista modelos: %s", error)
        return None
    return {name for item in models for name in (item.get("name"), item.get("model")) if isinstance(name, str)}


# Consulta /api/tags cada `poll_seconds` hasta que estén todos los modelos, sin rendirse nunca.
def wait_for_models(
    base_url: str,
    models: Iterable[str],
    *,
    warn_after_seconds: float,
    poll_seconds: float = MODELS_POLL_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    transport: httpx.BaseTransport | None = None,
) -> None:
    """Vuelve cuando los modelos están disponibles. Nunca lanza; si tarda más de `warn_after_seconds`, lo avisa una vez."""
    wanted = list(models)
    started = clock()
    announced = warned = False
    with httpx.Client(base_url=base_url, timeout=TAGS_TIMEOUT_SECONDS, transport=transport) as client:
        while True:
            listed = _listed_models(client)
            missing = [model for model in wanted if listed is None or not model_is_listed(model, listed)]
            if not missing:
                if announced:
                    logger.info("Modelos disponibles en Ollama después de %.0f s: %s", clock() - started, ", ".join(wanted))
                return
            if not announced:
                logger.info("Esperando a que Ollama termine de descargar %s (ollama-init).", ", ".join(missing))
                announced = True
            if not warned and clock() - started >= warn_after_seconds:
                logger.warning(
                    "Ollama todavía no tiene %s después de %.0f s; se sigue esperando. Revisá los logs de ollama-init "
                    "o corré: ollama pull %s",
                    ", ".join(missing), warn_after_seconds, " && ollama pull ".join(missing),
                )
                warned = True
            sleep(poll_seconds)
