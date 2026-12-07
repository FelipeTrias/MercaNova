"""Tests de la búsqueda híbrida (services/search.py): filtros en SQL + similitud en Chroma."""

import pytest
from sqlalchemy.orm import Session

from app.db.models import Category
from app.rag.ingest import ingest_catalog
from app.services.catalog import CatalogError, CatalogScope
from app.services.search import category_in_query, search_products
from tests.catalog_data import seed_small_catalog
from tests.factories import make_product
from tests.rag_fakes import BrokenEmbedder, BrokenStore, memory_index


@pytest.mark.parametrize(("query", "category"), [
    ("Soy zurdo, preciso una computadora", "Laptops"),
    ("Busco un ratón", "Mice"),
    ("Busco un cable Ethernet para conectar mi computadora", None),
    ("Preciso una computadora de escritorio", None),
    ("Quiero una computadora y un mouse", None),
])
def test_reconoce_el_articulo_en_espanol_sin_confundir_sus_accesorios(query: str, category: str | None) -> None:
    assert category_in_query(query, ["Laptops", "Mice"]) == category


@pytest.fixture
def db(db_session: Session) -> Session:
    seed_small_catalog(db_session)
    return db_session


def test_busqueda_limita_las_alternativas_a_las_categorias_mencionadas(db: Session) -> None:
    for order, (prefix, category) in enumerate([("LAP", "Laptops"), ("MSE", "Mice")], start=4):
        db.add(Category(subcategory_id=f"SC-{prefix}-1", category_id=f"CAT-{prefix}", category_name=category, subcategory_name="General", department="Computing", sort_order=order))
        make_product(db, f"MN-{prefix}-0001", name=category, category=category, price=100)

    outcome = search_products(db, "laptop o mouse por menos de 500", CatalogScope(max_price=499.99), sort="price_asc")

    assert {hit.summary.category for hit in outcome.hits} == {"Laptops", "Mice"}
    assert outcome.total_candidates == 2


@pytest.fixture
def index(db: Session):  # type: ignore[no-untyped-def]
    built = memory_index()
    ingest_catalog(db, built)
    return built


def _ids(outcome) -> list[str]:  # type: ignore[no-untyped-def]
    return [hit.summary.product_id for hit in outcome.hits]


def test_ssd_filtra_tipo_antes_de_ordenar_por_presupuesto(db_session: Session) -> None:
    ssd = make_product(db_session, "MN-SSD-0001", name="Portable Drive", category="External Storage", price=150)
    ssd.subcategory = "Portable SSD"
    make_product(db_session, "MN-WBC-0001", name="Gaming Camera", category="Webcams", price=199)
    db_session.commit()

    outcome = search_products(db_session, "SSD for gaming", CatalogScope(max_price=200), target_price=200)

    assert _ids(outcome) == ["MN-SSD-0001"]


@pytest.mark.parametrize("query", ["ethernet cable", "gaming ethernet cable", "printer cable"])
def test_articulo_inexistente_no_devuelve_otra_categoria(db_session: Session, query: str) -> None:
    make_product(db_session, "MN-WBC-0001", name="Gaming Camera", category="Webcams", price=199)
    make_product(db_session, "MN-SSD-0001", name="Portable Drive", category="External Storage", price=190)
    db_session.commit()

    outcome = search_products(db_session, query, CatalogScope(max_price=200), target_price=200)

    assert outcome.hits == []


def test_ordena_por_similitud_semantica(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones for office calls", CatalogScope(), index=index)

    assert outcome.semantic is True
    assert _ids(outcome)[0] == "MN-HEA-0001"
    assert outcome.hits[0].recommended_for == ["office work", "video calls"]
    assert outcome.hits[0].not_recommended_for == ["gaming"]


def test_filtros_sql_se_aplican_antes_de_la_similitud(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones for office calls", CatalogScope(max_price=100, in_stock=True), index=index)

    assert _ids(outcome) == ["MN-HEA-0002"]  # el de oficina cuesta 150 y el barato no tiene stock


def test_nunca_devuelve_inactivos_y_respeta_top_k(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones", CatalogScope(), index=index, top_k=2)

    assert len(outcome.hits) == 2
    assert "MN-HEA-0009" not in _ids(search_products(db, "retired headphones", CatalogScope(), index=index))


def test_precio_y_stock_salen_de_sqlite(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    hit = search_products(db, "monitor", CatalogScope(category="Monitors"), index=index).hits[0]

    assert hit.summary.current_price == 250.0
    assert hit.summary.available == 10


def test_sin_candidatos_devuelve_lista_vacia(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "monitor", CatalogScope(max_price=1), index=index)

    assert outcome.hits == []
    assert outcome.total_candidates == 0


def test_con_ollama_caido_usa_busqueda_por_palabras(db: Session) -> None:
    outcome = search_products(db, "gaming headphones", CatalogScope(), index=memory_index(BrokenEmbedder()))

    assert outcome.semantic is False
    assert _ids(outcome)[0] == "MN-HEA-0002"


def test_con_indice_vacio_usa_busqueda_por_palabras(db: Session) -> None:
    outcome = search_products(db, "monitor", CatalogScope(), index=memory_index())

    assert outcome.semantic is False
    assert _ids(outcome)[0] == "MN-MON-0001"


@pytest.mark.parametrize(
    ("query", "scope", "message"),
    [
        ("   ", CatalogScope(), "texto"),
        ("headphones", CatalogScope(category="Auriculares"), "Categorías válidas: Headphones, Monitors"),
        ("headphones", CatalogScope(brand="Sony"), "Marcas válidas"),
        ("headphones", CatalogScope(min_price=200, max_price=100), "mínimo"),
    ],
)
def test_errores_de_validacion(db: Session, index, query: str, scope: CatalogScope, message: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CatalogError, match=message):
        search_products(db, query, scope, index=index)


def test_top_k_fuera_de_rango(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CatalogError):
        search_products(db, "headphones", CatalogScope(), index=index, top_k=0)


def test_si_chroma_falla_usa_busqueda_por_palabras(db: Session) -> None:
    index = memory_index(store=BrokenStore())

    outcome = search_products(db, "headphones", CatalogScope(), index=index)

    assert outcome.semantic is False
    assert outcome.hits


def test_indice_parcial_sin_los_candidatos_usa_busqueda_por_palabras(db: Session) -> None:
    index = memory_index()
    ingest_catalog(db, index)
    index.store.delete(["MN-MON-0001"])  # el índice quedó desactualizado: le falta un candidato

    outcome = search_products(db, "monitor", CatalogScope(category="Monitors"), index=index)

    assert outcome.semantic is False
    assert _ids(outcome) == ["MN-MON-0001"]


# Bug de las evals (guard-compare-specs): "monitors" sin categoría y con un presupuesto que ningún monitor cumple
# devolvía los productos más parecidos de otra categoría (mouses).
def test_si_la_consulta_nombra_una_categoria_la_aplica_como_filtro(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    sin_monitores_baratos = search_products(db, "monitors", CatalogScope(max_price=200), index=index)
    monitores = search_products(db, "cheap monitor", CatalogScope(), index=index)

    assert sin_monitores_baratos.hits == []
    assert sin_monitores_baratos.category == "Monitors"
    assert _ids(monitores) == ["MN-MON-0001"]


def test_no_infiere_categoria_si_la_consulta_nombra_dos(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones and a monitor for the office", CatalogScope(), index=index)

    assert outcome.category is None
    assert {"MN-HEA-0001", "MN-MON-0001"} <= set(_ids(outcome))


def test_la_categoria_explicita_manda_sobre_la_consulta(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "monitor", CatalogScope(category="Headphones"), index=index)

    assert outcome.category == "Headphones"
    assert "MN-MON-0001" not in _ids(outcome)


# Bug de las evals (search-negation-brand): "un mouse, pero no de Kairo" no tenía cómo excluir una marca.
def test_excluye_marcas(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    outcome = search_products(db, "headphones for office calls", CatalogScope(exclude_brands=("aether",)), index=index)

    assert outcome.hits
    assert all(hit.summary.brand != "Aether" for hit in outcome.hits)


def test_marca_excluida_inexistente_es_error(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(CatalogError, match="Marcas válidas"):
        search_products(db, "headphones", CatalogScope(exclude_brands=("Sony",)), index=index)


def test_ordena_por_precio_cuando_se_pide(db: Session, index) -> None:  # type: ignore[no-untyped-def]
    baratos = search_products(db, "headphones", CatalogScope(), index=index, sort="price_asc")
    caros = search_products(db, "headphones", CatalogScope(), index=index, sort="price_desc", top_k=1)

    assert _ids(baratos) == ["MN-HEA-0003", "MN-HEA-0002", "MN-HEA-0001"]
    assert _ids(caros) == ["MN-HEA-0001"]
