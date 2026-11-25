"""Fixtures compartidas de pytest: SQLite en memoria, sesión y cliente HTTP (ver Skill mercanova-testing)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import build_engine, get_db, init_db
from app.main import create_app

DATASET_PATH = Path(__file__).resolve().parents[2] / "data" / "MercaNova_dataset_obligatorio_2.xlsx"


@pytest.fixture
def engine() -> Iterator[Engine]:
    """Base SQLite en memoria, limpia en cada test, con foreign keys activas."""
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    init_db(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """Sesión sobre la base en memoria."""
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def app(engine: Engine) -> FastAPI:
    """App sin lifespan (no toca la base real) con get_db apuntando a la base en memoria."""
    test_app = create_app(run_startup=False)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    test_app.dependency_overrides[get_db] = override_get_db
    return test_app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Cliente HTTP de la app de test."""
    return TestClient(app, raise_server_exceptions=False)
