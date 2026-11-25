"""Engine, sesiones y creación de tablas de SQLite."""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import models  # noqa: F401  (registra todas las tablas en Base.metadata)
from app.db.base import Base


class DatabaseError(Exception):
    """Error al abrir o inicializar la base de datos."""


# Activa las foreign keys en cada conexión (SQLite las trae apagadas por defecto).
def _enable_sqlite_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
    """Ejecuta PRAGMA foreign_keys=ON al conectar."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Crea un engine para la URL dada; si es un archivo SQLite, crea su carpeta.
def build_engine(database_url: str, **kwargs: Any) -> Engine:
    """Devuelve un engine configurado para SQLite con foreign keys activas."""
    if not database_url.strip():
        raise DatabaseError("DATABASE_URL está vacía. Configurala en .env (ver .env.example).")
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        raise DatabaseError(f"Solo se soporta SQLite y se recibió '{url.get_backend_name()}'.")
    if url.database and url.database != ":memory:":
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    kwargs.setdefault("connect_args", {"check_same_thread": False})
    engine = create_engine(database_url, **kwargs)
    event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


# Crea todas las tablas que falten (sin migraciones, ver D-18).
def init_db(engine: Engine) -> None:
    """Crea el esquema completo si no existe."""
    Base.metadata.create_all(engine)


# Engine único de la aplicación, construido a partir de DATABASE_URL.
@lru_cache
def get_engine() -> Engine:
    """Devuelve el engine de la app (cacheado)."""
    return build_engine(get_settings().database_url)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


# Dependencia de FastAPI: abre una sesión por request y la cierra al terminar.
def get_db() -> Iterator[Session]:
    """Entrega una sesión de SQLAlchemy por request."""
    session = _session_factory()()
    try:
        yield session
    finally:
        session.close()
