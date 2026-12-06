"""Seed manual: `uv run python -m app.seed` (idempotente) o `--reset` (borra y recarga). También arma el índice RAG."""

import argparse
import logging
import sys

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.base import Base
from app.db.session import get_engine, init_db
from app.rag.ingest import ensure_index, get_search_index
from app.rag.vector_store import reset_persistent_store
from app.seed.loader import ProductLoadError
from app.seed.seed import SeedError, run_seed


# Punto de entrada de la línea de comandos.
def main(argv: list[str] | None = None) -> int:
    """Corre el seed y devuelve el código de salida."""
    parser = argparse.ArgumentParser(description="Carga el Excel de la cátedra en SQLite.")
    parser.add_argument("--reset", action="store_true", help="Borra TODAS las tablas (incluidas órdenes) y recarga el catálogo.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    settings = get_settings()
    engine = get_engine()
    if args.reset:
        Base.metadata.drop_all(engine)
        reset_persistent_store(settings.chroma_path)
    init_db(engine)
    try:
        with Session(engine) as session:
            result = run_seed(session, settings.dataset_path)
    except (ProductLoadError, SeedError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Seed: {result.status} {result.counts}")
    with Session(engine) as session:
        index_result = ensure_index(session, get_search_index())
    print(f"Índice RAG: {index_result.status} ({index_result.total} productos)")
    if index_result.status == "unavailable":
        print("AVISO: Ollama no respondió; el índice se arma al arrancar el backend. La búsqueda usa texto simple mientras tanto.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
