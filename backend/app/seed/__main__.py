"""Seed manual: `uv run python -m app.seed` (idempotente) o `uv run python -m app.seed --reset` (borra y recarga)."""

import argparse
import logging
import sys

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.base import Base
from app.db.session import get_engine, init_db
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
    init_db(engine)
    try:
        with Session(engine) as session:
            result = run_seed(session, settings.dataset_path)
    except (ProductLoadError, SeedError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Seed: {result.status} {result.counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
