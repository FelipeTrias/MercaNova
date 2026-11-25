"""Tests del seed con el Excel real de la cátedra."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import InventoryItem, Price, Product, ProductRelation, ProductSpec, Warehouse
from app.seed.seed import SeedError, run_seed, seed_database
from app.seed.loader import load_catalog
from tests.conftest import DATASET_PATH


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_run_seed_carga_todas_las_hojas_del_excel(db_session: Session) -> None:
    result = run_seed(db_session, DATASET_PATH)

    assert result.status == "seeded"
    assert _count(db_session, Product) == 360
    assert _count(db_session, ProductSpec) == 3000
    assert _count(db_session, Price) == 360
    assert _count(db_session, InventoryItem) == 1800
    assert _count(db_session, Warehouse) == 5
    assert _count(db_session, ProductRelation) == 1080


def test_run_seed_es_idempotente(db_session: Session) -> None:
    run_seed(db_session, DATASET_PATH)

    second = run_seed(db_session, DATASET_PATH)

    assert second.status == "skipped"
    assert _count(db_session, Product) == 360


def test_seed_respeta_los_casos_limite_del_dataset(db_session: Session) -> None:
    run_seed(db_session, DATASET_PATH)

    inactive = db_session.scalar(select(func.count()).select_from(Product).where(Product.active.is_(False)))
    totals = db_session.execute(select(InventoryItem.product_id, func.sum(InventoryItem.available_qty)).group_by(InventoryItem.product_id)).all()

    assert inactive == 17
    assert sum(1 for _, total in totals if total == 0) == 22


def test_seed_guarda_precios_en_centavos_exactos(db_session: Session) -> None:
    run_seed(db_session, DATASET_PATH)

    price = db_session.get(Price, "MN-MON-0001")

    assert price is not None
    assert price.current_price_cents == 46862
    assert price.list_price_cents == 49328


def test_seed_mantiene_el_invariante_de_stock(db_session: Session) -> None:
    run_seed(db_session, DATASET_PATH)

    broken = db_session.scalar(
        select(func.count()).select_from(InventoryItem).where(InventoryItem.available_qty != InventoryItem.on_hand_qty - InventoryItem.reserved_qty)
    )

    assert broken == 0


def test_seed_hace_rollback_si_falla_a_mitad(db_session: Session) -> None:
    data = load_catalog(DATASET_PATH)
    seed_database(db_session, data)

    with pytest.raises(SeedError):
        seed_database(db_session, data)  # claves primarias repetidas

    assert _count(db_session, Product) == 360
